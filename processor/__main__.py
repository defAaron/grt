"""Load realtime snapshots into TimescaleDB from the archive or from Redis Streams.

    uv run python -m processor --archive ~/grt-archive --day 2026-11-28   # replay
    uv run python -m processor                                            # consume grt.tu, grt.vp

Connection settings come from the usual libpq variables (PGHOST, PGUSER, ...).
"""

import argparse
import gzip
import socket
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from google.protobuf.message import DecodeError
from prometheus_client import Counter as Total
from prometheus_client import Gauge, Histogram

from common import metrics
from common.contracts import deserialize
from ingest.parse import parse_feed
from processor.process import STATIC_FEED, process_snapshot

FEEDS = tuple(STATIC_FEED)  # bus_tu, ion_tu, bus_vp, ion_vp
STREAMS = ("grt.tu", "grt.vp")

# Live-path metrics (docs/deploy.md, "Monitoring"); the same timestamps as ingest_timings
# (docs/contracts.md, "Ingest latency"). Archive replays are not counted.
SNAPSHOTS = Total("grt_processor_snapshots", "Snapshots committed to TimescaleDB from the stream", ["feed"])
PREDICTIONS = Total(
    "grt_processor_predictions",
    "stop_arrival_facts rows with a prediction, summed per committed snapshot",
    ["feed"],
)
UNDECODABLE = Total("grt_processor_undecodable", "Stream entries acknowledged without processing", ["stream"])
LAST_HEADER = Gauge(
    "grt_processor_last_header_timestamp_seconds",
    "header.timestamp (GRT clock) of the newest committed snapshot",
    ["feed"],
)
LAST_FETCH = Gauge(
    "grt_processor_last_fetch_timestamp_seconds",
    "Recorder fetch time of the newest committed snapshot",
    ["feed"],
)
LAST_COMMIT = Gauge(
    "grt_processor_last_commit_timestamp_seconds", "When the newest snapshot committed", ["feed"]
)
STREAM_TO_COMMIT = Histogram(
    "grt_processor_stream_to_commit_seconds",
    "Redis XADD (stream entry ID) to COMMIT; ingest_timings committed_at - published_at",
    ["feed"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 300, 900),
)
PROCESS = Histogram(
    "grt_processor_process_seconds",
    "Processor start to COMMIT on a monotonic clock; ingest_timings process_ms",
    ["feed"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
FETCH_TO_COMMIT = Histogram(
    "grt_processor_fetch_to_commit_seconds",
    "Recorder fetch to COMMIT (ingest latency); ingest_timings committed_at - fetched_at",
    ["feed"],
    buckets=(1, 2.5, 5, 10, 15, 20, 30, 45, 60, 120, 300, 900, 3600),
)
NEGATIVE = Total(
    "grt_processor_negative_latency",
    "Latencies below zero (clock skew between hosts or containers), counted instead of observed",
    ["feed", "stage"],
)


def observe(
    feed, fetch_unix_ms, header_unix_s, published_ms, started, committed, process_ms, predictions
) -> None:
    """Update the live-path metrics for one committed snapshot. Never raises."""
    with metrics.guard("processor metrics"):
        SNAPSHOTS.labels(feed).inc()
        if predictions:
            PREDICTIONS.labels(feed).inc(predictions)
        LAST_HEADER.labels(feed).set(header_unix_s)
        LAST_FETCH.labels(feed).set(fetch_unix_ms / 1000)
        LAST_COMMIT.labels(feed).set(committed)
        PROCESS.labels(feed).observe(max(process_ms, 0) / 1000)
        stages = [("fetch_to_commit", FETCH_TO_COMMIT, committed - fetch_unix_ms / 1000)]
        if published_ms is not None:
            stages.append(("stream_to_commit", STREAM_TO_COMMIT, committed - published_ms / 1000))
        for stage, histogram, seconds in stages:
            if seconds < 0:
                NEGATIVE.labels(feed, stage).inc()
            else:
                histogram.labels(feed).observe(seconds)


def archive_snapshots(archive: Path, days: list[str]):
    """Yield (feed, path) for the given UTC days in fetch order across all feeds."""
    paths = []
    for feed in FEEDS:
        for day in days:
            for path in (archive / "rt" / feed / day).glob("*.pb.gz"):
                paths.append((int(path.name.split(".")[0]), feed, path))
    for _, feed, path in sorted(paths):
        yield feed, path


def replay(conn, archive: Path, days: list[str]) -> Counter:
    return replay_paths(conn, archive_snapshots(archive, days))


def replay_paths(conn, snapshots, counts: Counter | None = None) -> Counter:
    """Process (feed, path) pairs in the given order; count empty and unreadable files."""
    counts = Counter() if counts is None else counts
    for feed, path in snapshots:
        try:
            raw = gzip.decompress(path.read_bytes())
            if not raw:  # GRT occasionally answers 200 with an empty body; the recorder keeps it
                counts["empty"] += 1
                continue
            msg = parse_feed(raw)
            if not msg.header.HasField("timestamp"):
                raise ValueError("missing header timestamp")
        except (DecodeError, OSError, ValueError, EOFError) as exc:
            print(f"skip unreadable {path}: {exc}", file=sys.stderr)
            counts["unreadable"] += 1
            continue
        process_snapshot(conn, feed, msg)
        counts[feed] += 1
    return counts


BLOCK_MS = 5000
# redis-py 8 defaults to a 5 s socket timeout, as long as the blocking read, so every idle stream
# raised TimeoutError and restarted the container. Keep the socket timeout well above BLOCK_MS.
SOCKET_TIMEOUT_S = BLOCK_MS / 1000 + 25


def redis_client(redis_url: str):
    from redis import Redis

    return Redis.from_url(redis_url, decode_responses=True, socket_timeout=SOCKET_TIMEOUT_S)


# One row per live snapshot (db/migrations/0005_ingest_timings.sql). The first commit wins.
RECORD_TIMING = """
INSERT INTO ingest_timings (feed_type, fetched_at, header_timestamp, published_at, started_at,
                            committed_at, process_ms, predictions)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (feed_type, fetched_at) DO NOTHING
"""


def _utc_ms(unix_ms: int | float) -> datetime:
    return datetime.fromtimestamp(unix_ms / 1000, UTC)


def entry_ms(entry: str) -> int | None:
    """Milliseconds part of a Redis stream entry ID ("<ms>-<seq>"), set by the Redis server clock."""
    try:
        return int(entry.split("-", 1)[0])
    except ValueError:
        return None


class TimingRecorder:
    """Write ingest_timings rows without ever stopping ingest.

    The snapshot is already committed when a timing is recorded, so a failure here only loses the
    measurement. If the table is missing (0005 not applied yet), timings turn off after one warning.
    """

    def __init__(self, conn):
        self.conn = conn
        self.enabled = True

    def record(
        self, feed, fetch_unix_ms, header_unix_s, published_ms, started, committed, process_ms, predictions
    ):
        if not self.enabled:
            return False
        row = (
            feed,
            _utc_ms(fetch_unix_ms),
            datetime.fromtimestamp(header_unix_s, UTC),
            None if published_ms is None else _utc_ms(published_ms),
            _utc_ms(started * 1000),
            _utc_ms(committed * 1000),
            process_ms,
            predictions,
        )
        try:
            self.conn.execute(RECORD_TIMING, row)
        except psycopg.errors.UndefinedTable:
            self.enabled = False
            print("ingest_timings missing; apply db/migrations/0005_ingest_timings.sql", file=sys.stderr)
            return False
        except psycopg.Error as exc:
            print(f"ingest timing not recorded for {feed} {fetch_unix_ms}: {exc}", file=sys.stderr)
            return False
        return True


def consume(conn, redis_url: str, group: str, consumer: str) -> None:
    timings = TimingRecorder(conn)
    with redis_client(redis_url) as client:
        start = "0"  # first re-read this consumer's unacknowledged entries, then new ones
        while True:
            batches = client.xreadgroup(
                group, consumer, dict.fromkeys(STREAMS, start), count=50, block=BLOCK_MS
            )
            if start == "0" and not any(batch for _, batch in batches or []):
                start = ">"
                continue
            for stream, batch in batches or []:
                for entry, fields in batch:
                    try:
                        snapshot = deserialize(stream, fields)
                    except (ValueError, KeyError) as exc:
                        print(f"ack undecodable {stream} {entry}: {exc}", file=sys.stderr)
                        metrics.safe("undecodable", lambda s=stream: UNDECODABLE.labels(s).inc())
                    else:
                        # conn is in autocommit mode, so process_snapshot's transaction has
                        # committed when it returns: committed is the time COMMIT came back.
                        started, tick = time.time(), time.monotonic()
                        predictions = process_snapshot(conn, snapshot.feed, snapshot.payload)
                        process_ms = (time.monotonic() - tick) * 1000
                        committed = time.time()
                        timing = (
                            snapshot.feed,
                            snapshot.fetch_unix_ms,
                            snapshot.payload.header.timestamp,
                            entry_ms(entry),
                            started,
                            committed,
                            process_ms,
                            predictions,
                        )
                        timings.record(*timing)
                        observe(*timing)
                    client.xack(stream, group, entry)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--archive", type=Path, help="replay archived files instead of reading Redis")
    parser.add_argument("--day", action="append", default=[], help="UTC archive day, YYYY-MM-DD (repeatable)")
    parser.add_argument("--redis-url", default="redis://localhost:6379/0")
    parser.add_argument("--group", default="processor")
    parser.add_argument("--consumer", default=socket.gethostname())
    args = parser.parse_args()
    with psycopg.connect(autocommit=True) as conn:
        if args.archive:
            if not args.day:
                parser.error("--archive needs at least one --day")
            print(dict(replay(conn, args.archive, args.day)), flush=True)
        else:
            metrics.serve_from_env()
            consume(conn, args.redis_url, args.group, args.consumer)


if __name__ == "__main__":
    main()
