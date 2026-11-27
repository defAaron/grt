import gzip
from pathlib import Path

import pytest

from common.contracts import STREAMS, deserialize
from ingest.parse import parse_feed, stream_record

FIXTURES = Path(__file__).with_name("fixtures")


@pytest.mark.parametrize("feed", ["bus_vp", "ion_vp", "bus_tu", "ion_tu", "alerts"])
def test_recorded_snapshot_round_trip(feed):
    raw = gzip.decompress((FIXTURES / f"{feed}.pb.gz").read_bytes())
    stream, record = stream_record(feed, 1000, raw, "snapshot.pb.gz")
    restored = deserialize(stream, record.fields())
    assert type(restored) is STREAMS[feed][1]
    assert restored == record
    assert restored.payload == parse_feed(raw)
    assert restored.payload.entity
    with pytest.raises(ValueError):
        deserialize(stream, record.fields() | {"schema_version": "2"})


def test_recorded_static_round_trip():
    raw = (FIXTURES / "ion_static.zip").read_bytes()
    stream, record = stream_record("ion_static", 2000, raw, "static/ion_static/2026-11-25/2000.zip")
    assert stream == "grt.static"
    assert (record.service_start, record.service_end) == ("20260705", "20280703")
    assert deserialize(stream, record.fields()) == record
