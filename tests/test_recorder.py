import gzip
import json

import pytest

from recorder.recorder import FetchResult, Recorder, archive_path, write_immutable


def make(feed="bus_vp", body=b"\x0a\x01x", ms=1_795_000_000_000, kind="rt", status=200):
    return FetchResult(feed, kind, ms, status, body, 5)


def test_write_immutable_refuses_overwrite(tmp_path):
    p = tmp_path / "a" / "x.pb.gz"
    write_immutable(p, b"one")
    with pytest.raises(FileExistsError):
        write_immutable(p, b"two")
    assert p.read_bytes() == b"one"
    assert [f.name for f in p.parent.iterdir()] == ["x.pb.gz"]  # no temp files left


def test_rt_stored_gzipped_with_utc_date_path(tmp_path):
    rec = Recorder(tmp_path)
    r = make()
    out = rec.store(r)
    path = tmp_path / out["path"]
    assert path == archive_path(tmp_path, r)
    assert path.parent.name == "2026-11-18"  # 1_795_000_000_000 ms is 2026-11-18 UTC
    assert gzip.decompress(path.read_bytes()) == r.body


def test_identical_payload_is_deduplicated_but_logged(tmp_path):
    rec = Recorder(tmp_path)
    first = rec.store(make(ms=1_795_000_000_000))
    second = rec.store(make(ms=1_795_000_015_000))
    assert first["path"] and not first["duplicate"]
    assert second["duplicate"] and second["path"] is None
    lines = (tmp_path / "manifest" / "2026-11-18.jsonl").read_text().splitlines()
    assert len(lines) == 2 and json.loads(lines[1])["duplicate"] is True


def test_failed_fetch_logged_not_stored(tmp_path):
    rec = Recorder(tmp_path)
    out = rec.store(FetchResult("bus_tu", "rt", 1_795_000_000_000, None, None, 10000, "TimeoutError: x"))
    assert out["path"] is None and out["error"]
    assert not (tmp_path / "rt").exists()


def test_static_stored_raw(tmp_path):
    rec = Recorder(tmp_path)
    out = rec.store(make(feed="bus_static", kind="static", body=b"PK\x03\x04zip"))
    assert out["path"].endswith(".zip")
    assert (tmp_path / out["path"]).read_bytes() == b"PK\x03\x04zip"
