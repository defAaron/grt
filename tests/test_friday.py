"""Archive replay and static refresh integration checks (Docker or CI services)."""

import shutil
from pathlib import Path
from zipfile import ZipFile

from common.contracts import STREAMS, deserialize
from ingest.poller import publish_once
from ingest.static_refresh import refresh
from tests.conftest import needs_db, needs_redis

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"


@needs_db
@needs_redis
def test_archive_groups_and_refresh(tmp_path, redis, pg):
    for feed in STREAMS:
        static = feed.endswith("_static")
        folder = tmp_path / ("static" if static else "rt") / feed / "2026-11-25"
        folder.mkdir(parents=True)
        if static:
            shutil.copy(FIXTURES / "ion_static.zip", folder / "1795650297319.zip")
        else:
            shutil.copy(FIXTURES / f"{feed}.pb.gz", folder / "1795650297319.pb.gz")

    assert publish_once(tmp_path, redis) == 7
    assert publish_once(tmp_path, redis) == 0
    streams = {stream: ">" for stream, _ in STREAMS.values()}
    batches = redis.xreadgroup("processor", "test", streams)
    assert {stream: len(batch) for stream, batch in batches} == {
        "grt.vp": 2,
        "grt.tu": 2,
        "grt.alerts": 1,
        "grt.static": 2,
    }
    for stream, batch in batches:
        for entry, fields in batch:
            assert deserialize(stream, fields).feed == fields["feed"]
            assert redis.xack(stream, "processor", entry) == 1

    assert refresh(tmp_path, pg) == 2
    assert refresh(tmp_path, pg) == 0
    folder = tmp_path / "static/bus_static/2026-11-25"
    changed = folder / "1795650297320.zip"
    shutil.copy(folder / "1795650297319.zip", changed)
    with ZipFile(changed, "a") as z:
        z.comment = b"second release"
    assert refresh(tmp_path, pg) == 1
    assert pg.execute("SELECT feed_type,count(*) FROM static_versions GROUP BY 1 ORDER BY 1").fetchall() == [
        ("bus_static", 2),
        ("ion_static", 1),
    ]
    for table in ("routes", "stops", "trips", "stop_times", "service_days"):
        assert pg.execute(f"SELECT count(DISTINCT version_id) FROM {table}").fetchone() == (3,)


@needs_db
def test_refresh_skips_a_non_zip_body(tmp_path, pg, capsys):
    """On 4 Dec the schedule URLs returned an HTTP 200 HTML maintenance page, archived as .zip."""
    page = b"<!DOCTYPE html><title>Website is being Updated</title>"
    for feed in ("bus_static", "ion_static"):
        folder = tmp_path / "static" / feed / "2026-12-04"
        folder.mkdir(parents=True)
        shutil.copy(FIXTURES / "ion_static.zip", folder / "1796363709299.zip")
        (folder / "1796363709300.zip").write_bytes(page)

    assert refresh(tmp_path, pg) == 2
    assert capsys.readouterr().err.count("not a zip file") == 2
    for feed in ("bus_static", "ion_static"):
        assert (tmp_path / "static" / feed / "2026-12-04/1796363709300.zip").read_bytes() == page
