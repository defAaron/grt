"""Processor replay on recorded files (GRT_TEST_COMPOSE=1 for the database checks)."""

import csv
import io
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from google.transit.gtfs_realtime_pb2 import FeedMessage

from ingest.static_refresh import refresh
from processor.__main__ import replay
from processor.process import STABLE_DROPOFF, _tu_rows, process_snapshot, service_date
from processor.rule_eval import expected_realized
from tests.conftest import needs_db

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


@needs_db
def test_replay_recorded_window_is_idempotent(pg):
    assert refresh(REPLAY, pg) == 2
    first = replay(pg, REPLAY, [DAY])
    assert dict(first) == {"bus_tu": 11, "bus_vp": 11, "ion_tu": 11, "ion_vp": 11}
    counts = {t: pg.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
    assert all(counts.values()), counts

    # Re-delivering every snapshot adds and changes nothing.
    replay(pg, REPLAY, [DAY])
    again = {t: pg.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
    assert again == counts

    # delay = predicted - scheduled, scheduled from stop_times in America/Toronto.
    assert pg.execute(
        """SELECT count(*) FROM stop_arrival_facts
           WHERE delay_seconds IS DISTINCT FROM
                 extract(epoch FROM predicted_at - scheduled_at)::integer"""
    ).fetchone() == (0,)
    zips = {feed: next((REPLAY / "static" / feed).glob("*/*.zip")) for feed in ("bus_static", "ion_static")}
    for feed_type, static in (("bus_tu", "bus_static"), ("ion_tu", "ion_static")):
        trip, seq, day, sched, predicted, delay = pg.execute(
            """SELECT trip_id, stop_sequence, service_date, scheduled_at, predicted_at, delay_seconds
               FROM stop_arrival_facts WHERE feed_type = %s AND predicted_at IS NOT NULL
               ORDER BY header_timestamp, entity_id, stop_sequence LIMIT 1""",
            (feed_type,),
        ).fetchone()
        assert sched == scheduled(zips[static], trip, seq, day)
        assert delay == (predicted - sched).total_seconds()

    # Never joined to a schedule outside its window or before it was seen.
    assert pg.execute(
        """SELECT count(*) FROM stop_arrival_facts f JOIN static_versions v USING (version_id)
           WHERE f.service_date NOT BETWEEN v.service_start AND v.service_end
              OR v.first_seen > f.header_timestamp"""
    ).fetchone() == (0,)

    # Realized arrivals match the file-only implementation of the rule.
    got = {
        (mode, d.strftime("%Y%m%d"), trip, seq): (int(at.timestamp()), source)
        for mode, d, trip, seq, at, source in pg.execute(
            """SELECT left(v.feed_type, 3), r.service_date, r.trip_id, r.stop_sequence,
                      r.realized_at, r.source
               FROM realized_arrivals r JOIN static_versions v USING (version_id)"""
        )
    }
    resolvable = {
        (mode, d.strftime("%Y%m%d"), trip, seq)
        for mode, d, trip, seq in pg.execute(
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
    assert pg.execute("SELECT count(*) FROM arrival_delays WHERE delay_seconds IS NULL").fetchone() == (0,)


@needs_db
def test_wrong_start_date_leaves_stops_unresolved(pg, tmp_path):
    """30 Nov: the feed labelled trips running that evening with the next day's start_date."""
    from tests.conftest import calendar_only_zip
    from tests.rt import trip_update, vehicle

    archive = tmp_path / "archive"
    calendar_only_zip(archive / "static/bus_static/2026-11-25/1795636605590.zip", date(2026, 12, 20), days=40)
    calendar_only_zip(archive / "static/ion_static/2026-11-25/1795636605590.zip", date(2028, 7, 3))
    refresh(archive, pg)
    tz = ZoneInfo("America/Toronto")
    # Trip T1 is scheduled 23:50/23:51 local; it runs on 30 Nov, observed then.
    at = [int(datetime(2026, 11, 30, 23, 50 + i, tzinfo=tz).timestamp()) for i in range(2)]
    header = at[0] - 60
    for start in ("20261201", "20261130"):  # wrong label first, then the right one
        process_snapshot(pg, "bus_tu", trip_update(header, "T1", start, [(1, "1", at[0]), (2, "2", at[1])]))
        process_snapshot(pg, "bus_vp", vehicle(at[0], "T1", start, 2))  # STOPPED_AT the stop at seq 1
        header += 1
    facts = pg.execute("SELECT service_date, delay_seconds FROM stop_arrival_facts ORDER BY 1, 2").fetchall()
    assert facts == [(date(2026, 11, 30), 0), (date(2026, 11, 30), 0)]
    realized = pg.execute("SELECT service_date, source FROM realized_arrivals").fetchall()
    assert realized == [(date(2026, 11, 30), "stopped_at")]


def plan_relations(node):
    """Every relation name in an EXPLAIN (FORMAT JSON) plan, repeated once per scan."""
    if "Relation Name" in node:
        yield node["Relation Name"]
    for child in node.get("Plans", ()):
        yield from plan_relations(child)


@needs_db
def test_dropoff_skips_old_chunks_when_finding_the_previous_snapshot(pg):
    refresh(REPLAY, pg)
    replay(pg, REPLAY, [DAY])
    # Copy one fact 30 days back so that an old chunk exists.
    pg.execute(
        """INSERT INTO stop_arrival_facts (feed_type, header_timestamp, entity_id, version_id, trip_id,
                                           stop_sequence, service_date, scheduled_at, predicted_at)
           SELECT feed_type, header_timestamp - interval '30 days', entity_id, version_id, trip_id,
                  stop_sequence, service_date, scheduled_at, predicted_at
           FROM stop_arrival_facts WHERE predicted_at IS NOT NULL LIMIT 1"""
    )
    old_chunk, header = pg.execute(
        """SELECT (SELECT c.relname FROM stop_arrival_facts f JOIN pg_class c ON c.oid = f.tableoid
                   ORDER BY f.header_timestamp LIMIT 1),
                  (SELECT max(header_timestamp) FROM stop_arrival_facts)"""
    ).fetchone()
    params = {"feed": "bus_tu", "header": header, "stable": 30}
    plan = pg.execute("EXPLAIN (FORMAT JSON) " + STABLE_DROPOFF, params).fetchone()[0][0]["Plan"]
    # Only the per-stop "last two predictions" lookup, an index probe with LIMIT 2, may reach it.
    assert list(plan_relations(plan)).count(old_chunk) == 1
