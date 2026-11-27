"""Publish a pass over completed realtime files in an immutable recorder archive."""
import argparse
import gzip
from pathlib import Path

from redis import Redis

from common.contracts import STREAMS
from ingest.parse import stream_record

# Atomically record publication even when concurrent passes discover the same file.
PUBLISH = """
if redis.call('SISMEMBER', KEYS[2], ARGV[1]) == 1 then return 0 end
redis.call('XADD', KEYS[1], '*', unpack(ARGV, 2))
redis.call('SADD', KEYS[2], ARGV[1])
return 1
"""


def publish_once(archive: Path, client: Redis) -> int:
    rt = archive / "rt"
    if not rt.is_dir():
        raise ValueError(f"missing realtime archive: {rt}")
    published = 0
    for path in sorted(rt.glob("*/*/*.pb.gz")):
        feed = path.parents[1].name
        stream = STREAMS[feed][0]
        key = path.relative_to(archive).as_posix()
        seen = f"{stream}:published:v1"
        if client.sismember(seen, key):
            continue
        raw = gzip.decompress(path.read_bytes())
        _, record = stream_record(feed, int(path.name.removesuffix(".pb.gz")), raw, key)
        args = [value for pair in record.fields().items() for value in pair]
        published += client.eval(PUBLISH, 2, stream, seen, key, *args)
    return published


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--redis-url", default="redis://localhost:6379/0")
    args = parser.parse_args()
    print(f"Published {publish_once(args.archive, Redis.from_url(args.redis_url))} snapshots")


if __name__ == "__main__":
    main()
