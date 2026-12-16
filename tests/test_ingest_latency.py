"""Ingest latency: timing capture in the processor and the read-only report."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest
from google.transit.gtfs_realtime_pb2 import FeedMessage, TripUpdate

import processor.__main__ as proc
from common.contracts import TripUpdates
from quality.ingest_latency import (
    build_report,
    latency_report,
    main,
    percentile,
    render,
    summarize,
    toronto_range,
    weekly_rows,
)
from tests.conftest import ROOT, calendar_only_zip, needs_db

TORONTO = ZoneInfo("America/Toronto")
T0 = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)


def at(ms: float) -> datetime:
    return T0 + timedelta(milliseconds=ms)


def row(feed, fetch, publish, start, commit, process_ms, predictions=None):
    """A synthetic ingest_timings row, times in ms after T0."""
    return (
        feed,
        at(fetch),
        None if publish is None else at(publish),
        at(start),
        at(commit),
        process_ms,
        predictions,
    )


# --- percentiles and stage breakdown --------------------------------------------------------


def test_percentile_is_nearest_rank():
    values = [float(v) for v in range(1, 101)]
    assert [percentile(values, p) for p in (50, 90, 99, 100)] == [50, 90, 99, 100]
    assert percentile([10.0, 20.0, 30.0], 50) == 20  # always a measured value, never interpolated
    assert percentile([10.0, 20.0, 30.0], 99) == 30
    assert percentile([7.0], 1) == 7
    with pytest.raises(ValueError):
        percentile([], 50)


def test_summarize_counts_negative_latencies_as_clock_skew():
    s = summarize([300.0, -20.0, 100.0, 200.0])
    assert s == {
        "count": 4,
        "p50_ms": 100.0,
        "p90_ms": 300.0,
        "p99_ms": 300.0,
        "max_ms": 300.0,
        "negative": 1,
    }
    assert summarize([]) == {"count": 0}


def test_latency_report_splits_stages_and_feeds():
    rows = [
        row("bus_tu", 0, 9_000, 9_050, 9_450, 400.0, 120),
        row("bus_tu", 30_000, 41_000, 41_010, 41_310, 300.0, 100),
        row("bus_vp", 0, 2_000, 2_005, 2_025, 20.0),
        row("ion_tu", 0, None, 5_000, 5_100, 100.0, 5),  # no stream ID: only end-to-end and process
    ]
    report = latency_report(rows)
    assert list(report) == ["all", "bus_tu", "ion_tu", "bus_vp"]
    bus = report["bus_tu"]
    assert bus["end_to_end"]["count"] == 2 and bus["end_to_end"]["max_ms"] == 11_310
    assert bus["fetch_to_stream"]["p50_ms"] == 9_000 and bus["fetch_to_stream"]["max_ms"] == 11_000
    assert bus["stream_to_start"]["max_ms"] == 50
    assert bus["process"]["p99_ms"] == 400
    assert bus["stream_to_commit"]["p50_ms"] == 310 and bus["stream_to_commit"]["max_ms"] == 450
    assert report["ion_tu"]["fetch_to_stream"] == {"count": 0}
    assert report["all"]["end_to_end"]["count"] == 4
    assert report["all"]["end_to_end"]["p50_ms"] == 5_100
    assert report["all"]["fetch_to_stream"]["count"] == 3


def test_range_uses_toronto_midnight_across_dst():
    start, end = toronto_range(date(2026, 10, 31), date(2026, 11, 2))  # DST ends 1 Nov 2026
    assert start.utcoffset() == timedelta(hours=-4) and end.utcoffset() == timedelta(hours=-5)
    assert start.astimezone(UTC) == datetime(2026, 10, 31, 4, tzinfo=UTC)
    with pytest.raises(ValueError):
        toronto_range(date(2026, 12, 2), date(2026, 12, 2))


def test_weekly_rows_flag_weeks_the_range_cuts():
    rows = [(date(2026, 11, 30), 10, 2), (date(2026, 12, 7), 70, 14), (date(2026, 12, 14), 30, 6)]
    weeks = weekly_rows(rows, date(2026, 12, 2), date(2026, 12, 21))
    assert [w["partial"] for w in weeks] == [True, False, False]
    assert weeks[1] == {"week_start": "2026-12-07", "predictions": 70, "snapshots": 14, "partial": False}


def test_render_lists_every_stage_and_week():
    report = {
        "since": "2026-12-14",
        "until": "2026-12-21",
        "latency": latency_report([row("bus_tu", 0, 9_000, 9_050, 9_450, 400.0, 120)]),
        "weekly_predictions": weekly_rows(
            [(date(2026, 12, 14), 1_234_567, 9)], date(2026, 12, 14), date(2026, 12, 21)
        ),
    }
    text = render(report)
    stages = ("end_to_end", "fetch_to_stream", "stream_to_start", "process", "stream_to_commit")
    for needle in ("[all]", "[bus_tu]", *stages):
        assert needle in text
    assert "9,450.0" in text and "1,234,567" in text and "partial" not in text


def test_cli_rejects_an_empty_range():
    with pytest.raises(SystemExit):
        main(["--since", "2026-12-14", "--until", "2026-12-14"])


# --- timing capture in the processor ------------------------------------------------------------


class FakeConn:
    def __init__(self, error=None):
        self.error, self.rows = error, []

    def execute(self, sql, params):
        if self.error:
            raise self.error
        self.rows.append(params)


def test_entry_ms_reads_the_redis_clock_from_the_entry_id():
    assert proc.entry_ms("1797267368084-3") == 1797267368084
    assert proc.entry_ms("bogus") is None


def test_recorder_writes_utc_timestamps():
    conn = FakeConn()
    timings = proc.TimingRecorder(conn)
    assert timings.record(
        "bus_tu", 1797267368084, 1797267360, 1797267377084, 1797267377.1, 1797267377.5, 400.0, 7
    )
    feed, fetched, header, published, started, committed, process_ms, predictions = conn.rows[0]
    assert feed == "bus_tu" and process_ms == 400.0 and predictions == 7
    assert fetched == datetime(2026, 12, 14, 16, 56, 8, 84000, tzinfo=UTC)
    assert header == datetime(2026, 12, 14, 16, 56, tzinfo=UTC)
    assert (published - fetched).total_seconds() == 9
    assert round((committed - fetched).total_seconds(), 3) == 9.416


def test_missing_table_turns_timings_off_without_stopping_ingest(capsys):
    conn = FakeConn(psycopg.errors.UndefinedTable("relation ingest_timings does not exist"))
    timings = proc.TimingRecorder(conn)
    assert not timings.record("bus_vp", 1, 1, None, 1.0, 1.0, 1.0, None)
    assert not timings.enabled and "0005_ingest_timings.sql" in capsys.readouterr().err
    conn.error = None
    assert not timings.record("bus_vp", 2, 1, None, 1.0, 1.0, 1.0, None) and conn.rows == []


def test_other_database_errors_only_lose_that_measurement():
    conn = FakeConn(psycopg.OperationalError("server closed the connection"))
    timings = proc.TimingRecorder(conn)
    assert not timings.record("bus_vp", 1, 1, None, 1.0, 1.0, 1.0, None)
    assert timings.enabled


class Done(Exception):
    pass


class FakeRedis:
    def __init__(self, batches):
        self.batches, self.acked = list(batches), []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def xreadgroup(self, group, consumer, streams, count, block):
        if not self.batches:
            raise Done
        return self.batches.pop(0)

    def xack(self, stream, group, entry):
        self.acked.append(entry)


def test_consume_times_each_committed_snapshot(monkeypatch):
    msg = FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = 1797267360
    fields = TripUpdates("bus_tu", 1797267368084, msg).fields()
    client = FakeRedis([[("grt.tu", [("1797267377084-0", fields), ("1797267377090-0", {"feed": "?"})])]])
    monkeypatch.setattr(proc, "redis_client", lambda url: client)
    monkeypatch.setattr(proc, "process_snapshot", lambda conn, feed, payload: 42)
    conn = FakeConn()
    with pytest.raises(Done):
        proc.consume(conn, "redis://unused", "processor", "test")
    assert client.acked == ["1797267377084-0", "1797267377090-0"]  # the undecodable one too
    (timing,) = conn.rows  # only the processed snapshot is timed
    feed, fetched, header, published, started, committed, process_ms, predictions = timing
    assert (feed, predictions) == ("bus_tu", 42)
    assert fetched == datetime.fromtimestamp(1797267368.084, UTC)
    assert published == datetime.fromtimestamp(1797267377.084, UTC)
    assert started <= committed and process_ms >= 0


# --- against a migrated database ---------------------------------------------------------------


@needs_db
def test_migration_is_additive_and_repeatable(pg):
    migration = (ROOT / "db/migrations/0005_ingest_timings.sql").read_text()
    pg.execute(migration)  # second application (the fixture ran it once) is a no-op
    pg.execute(migration)
    (hypertable,) = pg.execute(
        "SELECT count(*) FROM timescaledb_information.hypertables WHERE hypertable_name = 'ingest_timings'"
    ).fetchone()
    assert hypertable == 1


@needs_db
def test_timings_and_weekly_predictions_round_trip(pg, tmp_path):
    from ingest.static_refresh import refresh
    from processor.process import process_snapshot

    archive = tmp_path / "archive"
    calendar_only_zip(archive / "static/bus_static/2026-11-25/1795636605590.zip", date(2026, 12, 20), days=40)
    calendar_only_zip(archive / "static/ion_static/2026-11-25/1795636605590.zip", date(2028, 7, 3))
    refresh(archive, pg)

    def snapshot(header: datetime) -> FeedMessage:
        msg = FeedMessage()
        msg.header.gtfs_realtime_version = "2.0"
        msg.header.timestamp = int(header.timestamp())
        tu = msg.entity.add(id="e1").trip_update
        tu.trip.trip_id, tu.trip.start_date = "T1", "20261214"
        first = tu.stop_time_update.add(stop_sequence=1, stop_id="1")
        first.arrival.time = int(header.timestamp()) + 420
        skipped = tu.stop_time_update.add(stop_sequence=2, stop_id="2")
        skipped.schedule_relationship = TripUpdate.StopTimeUpdate.SKIPPED
        return msg

    header = datetime(2026, 12, 14, 23, 45, tzinfo=TORONTO)
    timings = proc.TimingRecorder(pg)
    for n in range(3):
        msg = snapshot(header + timedelta(seconds=30 * n))
        assert process_snapshot(pg, "bus_tu", msg) == 1  # the skipped stop has no prediction
        assert process_snapshot(pg, "bus_tu", msg) == 1  # a redelivery changes nothing
        fetch_ms = msg.header.timestamp * 1000 + 2_000
        commit = fetch_ms / 1000 + 10 + n
        assert timings.record(
            "bus_tu", fetch_ms, msg.header.timestamp, fetch_ms + 9_000, commit - 0.5, commit, 500.0, 1
        )
        assert timings.record("bus_tu", fetch_ms, msg.header.timestamp, None, commit, commit + 60, 1.0, 1)

    report = build_report(pg, date(2026, 12, 14), date(2026, 12, 21))
    stages = report["latency"]["bus_tu"]
    assert stages["end_to_end"] == {
        "count": 3,
        "p50_ms": 11_000.0,
        "p90_ms": 12_000.0,
        "p99_ms": 12_000.0,
        "max_ms": 12_000.0,
        "negative": 0,
    }  # the first commit of each snapshot wins over the later duplicate
    assert stages["fetch_to_stream"]["p99_ms"] == 9_000 and stages["process"]["max_ms"] == 500
    assert stages["stream_to_commit"]["max_ms"] == 3_000  # commit - XADD = 1 s + n
    assert report["weekly_predictions"] == [
        {"week_start": "2026-12-14", "predictions": 3, "snapshots": 3, "partial": False}
    ]
    assert build_report(pg, date(2026, 12, 21), date(2026, 12, 28))["latency"] == {}
