"""The publisher skips and counts empty or corrupt snapshots (GRT_TEST_COMPOSE=1)."""

import gzip
import shutil
from collections import Counter
from pathlib import Path

from ingest.poller import publish_once
from tests.conftest import needs_redis

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@needs_redis
def test_empty_and_corrupt_snapshots_are_skipped_once(tmp_path, redis):
    day = tmp_path / "rt" / "bus_tu" / "2026-11-28"
    day.mkdir(parents=True)
    shutil.copy(FIXTURES / "bus_tu.pb.gz", day / "1795838100000.pb.gz")
    (day / "1795838177072.pb.gz").write_bytes(gzip.compress(b""))  # recorded empty 200 body
    (day / "1795873814261.pb.gz").write_bytes(gzip.compress(b"\x0a\xff\xff\xff"))  # corrupt protobuf
    (day / "1795873900000.pb.gz").write_bytes(b"not gzip")
    before = {p.name: p.read_bytes() for p in day.iterdir()}

    skipped = Counter()
    assert publish_once(tmp_path, redis, skipped=skipped) == 1
    assert skipped == {"empty": 1, "unreadable": 2}
    assert redis.xlen("grt.tu") == 1

    skipped = Counter()
    assert publish_once(tmp_path, redis, skipped=skipped) == 0
    assert skipped == {}  # remembered, not re-read every pass
    assert redis.scard("grt.tu:skipped:v1") == 3

    assert {p.name: p.read_bytes() for p in day.iterdir()} == before  # archive untouched


@needs_redis
def test_streams_are_trimmed_and_older_files_left_for_backfill(tmp_path, redis):
    day = tmp_path / "rt" / "bus_tu" / "2026-11-28"
    old = tmp_path / "rt" / "bus_tu" / "2026-11-27"
    day.mkdir(parents=True)
    old.mkdir(parents=True)
    shutil.copy(FIXTURES / "bus_tu.pb.gz", old / "1795750000000.pb.gz")
    for i in range(30):
        shutil.copy(FIXTURES / "bus_tu.pb.gz", day / f"{1795838100000 + i * 30000}.pb.gz")
    since = 1795838100000 + 5 * 30000

    assert publish_once(tmp_path, redis, since_ms=since, maxlen=10) == 25
    assert redis.xlen("grt.tu") < 25  # approximate MAXLEN trims whole macro nodes
    published = redis.smembers("grt.tu:published:v1")
    assert len(published) == 25
    assert not any(k.endswith(("/1795750000000.pb.gz", "/1795838100000.pb.gz")) for k in published)
    assert publish_once(tmp_path, redis, since_ms=since, maxlen=10) == 0


@needs_redis
def test_processor_waits_out_an_idle_stream(redis):
    """An empty stream must block for BLOCK_MS and return, not time out the socket."""
    from processor.__main__ import BLOCK_MS, redis_client

    url = "redis://{host}:{port}/0".format(**redis.connection_pool.connection_kwargs)
    with redis_client(url) as client:
        client.xgroup_create("grt.tu", "processor", id="0-0", mkstream=True)
        assert client.xreadgroup("processor", "t", {"grt.tu": ">"}, count=1, block=BLOCK_MS) == []
