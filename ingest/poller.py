"""Publish a pass over completed files in an immutable recorder archive."""

import argparse
import gzip
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from google.protobuf.message import DecodeError
from redis import Redis
from redis.exceptions import ResponseError

from common.contracts import STREAMS
from ingest.parse import stream_record

# Atomically record publication even when concurrent passes discover the same file. Streams are
# trimmed to about ARGV[2] entries: a bus trip update is ~1.1 MB of JSON, so an untrimmed stream
# grows by gigabytes a day. Entries trimmed before the processor read them are recovered by
# replaying the archive (processor.backfill), which stays the source of truth.
PUBLISH = """
if redis.call('SISMEMBER', KEYS[2], ARGV[1]) == 1 then return 0 end
redis.call('XADD', KEYS[1], 'MAXLEN', '~', ARGV[2], '*', unpack(ARGV, 3))
redis.call('SADD', KEYS[2], ARGV[1])
return 1
"""
MAXLEN = 500  # ~2 h of grt.tu at the recorder's cadence


def ensure_groups(client: Redis, group: str) -> None:
    for stream in sorted({stream for stream, _ in STREAMS.values()}):
        try:
            client.xgroup_create(stream, group, id="0-0", mkstream=True)
        except ResponseError as exc:
            if not str(exc).startswith("BUSYGROUP "):
                raise


def publish_once(
    archive: Path,
    client: Redis,
    group: str = "processor",
    skipped: Counter | None = None,
    since_ms: int = 0,
    maxlen: int = MAXLEN,
) -> int:
    """Publish unseen archive files fetched at or after `since_ms`. Empty or unreadable files are
    counted in `skipped` ("empty", "unreadable"), remembered per stream and never retried; the
    files stay untouched. Older files are left for processor.backfill and never marked."""
    skipped = Counter() if skipped is None else skipped
    rt = archive / "rt"
    if not rt.is_dir():
        raise ValueError(f"missing realtime archive: {rt}")
    ensure_groups(client, group)
    first_day = datetime.fromtimestamp(since_ms / 1000, UTC).date().isoformat()
    published = 0
    pending = []
    for feed, (stream, _) in STREAMS.items():
        static = feed.endswith("_static")
        directory = archive / ("static" if static else "rt") / feed
        seen = f"{stream}:published:v1"
        bad = f"{stream}:skipped:v1"
        for day in directory.glob("*"):
            if day.name < first_day:  # UTC day folders, YYYY-MM-DD
                continue
            paths = list(day.glob("*.zip" if static else "*.pb.gz"))
            if not paths:
                continue
            keys = [path.relative_to(archive).as_posix() for path in paths]
            sent = client.smismember(seen, keys)
            dropped = client.smismember(bad, keys)
            for path, key, done, skip in zip(paths, keys, sent, dropped, strict=True):
                fetched = int(path.name.split(".")[0])
                if not done and not skip and fetched >= since_ms:
                    pending.append((fetched, path, key, feed, stream, seen))

    for timestamp, path, key, feed, stream, seen in sorted(pending):
        try:
            raw = path.read_bytes()
            if path.suffix == ".gz":
                raw = gzip.decompress(raw)
            if not raw:
                reason = "empty"  # GRT sometimes answers 200 with an empty body
            else:
                _, record = stream_record(feed, timestamp, raw, key)
                reason = None
        except (DecodeError, ValueError, OSError, EOFError) as exc:
            reason = "unreadable"
            print(f"skip unreadable {key}: {exc}", file=sys.stderr)
        if reason:
            client.sadd(f"{stream}:skipped:v1", key)
            skipped[reason] += 1
            continue
        args = [value for pair in record.fields().items() for value in pair]
        published += client.eval(PUBLISH, 2, stream, seen, key, maxlen, *args)
    return published


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--redis-url", default="redis://localhost:6379/0")
    parser.add_argument("--group", default="processor")
    parser.add_argument("--watch", action="store_true", help="rescan every 15 seconds")
    parser.add_argument("--since-ms", type=int, default=0, help="skip files fetched before this time")
    parser.add_argument("--maxlen", type=int, default=MAXLEN, help="approximate entries kept per stream")
    args = parser.parse_args()
    with Redis.from_url(args.redis_url) as client:
        while True:
            skipped = Counter()
            published = publish_once(args.archive, client, args.group, skipped, args.since_ms, args.maxlen)
            print(f"Published {published} snapshots, skipped {dict(skipped)}", flush=True)
            if not args.watch:
                break
            time.sleep(15)


if __name__ == "__main__":
    main()
