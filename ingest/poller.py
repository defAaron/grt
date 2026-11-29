"""Publish a pass over completed files in an immutable recorder archive."""

import argparse
import gzip
import time
from pathlib import Path

from redis import Redis
from redis.exceptions import ResponseError

from common.contracts import STREAMS
from ingest.parse import stream_record

# Atomically record publication even when concurrent passes discover the same file.
PUBLISH = """
if redis.call('SISMEMBER', KEYS[2], ARGV[1]) == 1 then return 0 end
redis.call('XADD', KEYS[1], '*', unpack(ARGV, 2))
redis.call('SADD', KEYS[2], ARGV[1])
return 1
"""


def ensure_groups(client: Redis, group: str) -> None:
    for stream in sorted({stream for stream, _ in STREAMS.values()}):
        try:
            client.xgroup_create(stream, group, id="0-0", mkstream=True)
        except ResponseError as exc:
            if not str(exc).startswith("BUSYGROUP "):
                raise


def publish_once(archive: Path, client: Redis, group: str = "processor") -> int:
    rt = archive / "rt"
    if not rt.is_dir():
        raise ValueError(f"missing realtime archive: {rt}")
    ensure_groups(client, group)
    published = 0
    pending = []
    for feed, (stream, _) in STREAMS.items():
        static = feed.endswith("_static")
        directory = archive / ("static" if static else "rt") / feed
        seen = f"{stream}:published:v1"
        for day in directory.glob("*"):
            paths = list(day.glob("*.zip" if static else "*.pb.gz"))
            if not paths:
                continue
            keys = [path.relative_to(archive).as_posix() for path in paths]
            for path, key, sent in zip(paths, keys, client.smismember(seen, keys), strict=True):
                if not sent:
                    pending.append((int(path.name.split(".")[0]), path, key, feed, stream, seen))

    for timestamp, path, key, feed, stream, seen in sorted(pending):
        raw = path.read_bytes()
        if path.suffix == ".gz":
            raw = gzip.decompress(raw)
        _, record = stream_record(feed, timestamp, raw, key)
        args = [value for pair in record.fields().items() for value in pair]
        published += client.eval(PUBLISH, 2, stream, seen, key, *args)
    return published


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--redis-url", default="redis://localhost:6379/0")
    parser.add_argument("--group", default="processor")
    parser.add_argument("--watch", action="store_true", help="rescan every 15 seconds")
    args = parser.parse_args()
    with Redis.from_url(args.redis_url) as client:
        while True:
            print(f"Published {publish_once(args.archive, client, args.group)} snapshots", flush=True)
            if not args.watch:
                break
            time.sleep(15)


if __name__ == "__main__":
    main()
