"""The publisher skips and counts empty or corrupt snapshots (GRT_TEST_COMPOSE=1)."""

import gzip
import os
import shutil
from collections import Counter
from pathlib import Path

import pytest
from redis import Redis

from ingest.poller import publish_once
from tests.test_friday import container

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.mark.skipif(os.getenv("GRT_TEST_COMPOSE") != "1", reason="requires Docker")
def test_empty_and_corrupt_snapshots_are_skipped_once(tmp_path):
    day = tmp_path / "rt" / "bus_tu" / "2026-11-28"
    day.mkdir(parents=True)
    shutil.copy(FIXTURES / "bus_tu.pb.gz", day / "1795838100000.pb.gz")
    (day / "1795838177072.pb.gz").write_bytes(gzip.compress(b""))  # recorded empty 200 body
    (day / "1795873814261.pb.gz").write_bytes(gzip.compress(b"\x0a\xff\xff\xff"))  # corrupt protobuf
    (day / "1795873900000.pb.gz").write_bytes(b"not gzip")
    before = {p.name: p.read_bytes() for p in day.iterdir()}

    with container("redis:7.4-alpine", 6379) as port, Redis(port=port, decode_responses=True) as client:
        skipped = Counter()
        assert publish_once(tmp_path, client, skipped=skipped) == 1
        assert skipped == {"empty": 1, "unreadable": 2}
        assert client.xlen("grt.tu") == 1

        skipped = Counter()
        assert publish_once(tmp_path, client, skipped=skipped) == 0
        assert skipped == {}  # remembered, not re-read every pass
        assert client.scard("grt.tu:skipped:v1") == 3

    assert {p.name: p.read_bytes() for p in day.iterdir()} == before  # archive untouched
