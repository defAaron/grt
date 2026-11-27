"""Run the archive integration checks with GRT_TEST_COMPOSE=1."""

import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

import psycopg
import pytest
from redis import Redis

from common.contracts import STREAMS, deserialize
from ingest.poller import publish_once
from ingest.static_refresh import refresh

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"


@contextmanager
def container(image, port, *options):
    cid = subprocess.check_output(
        ["docker", "run", "-d", "-p", f"127.0.0.1::{port}", *options, image], text=True
    ).strip()
    try:
        addr = subprocess.check_output(["docker", "port", cid, str(port)], text=True).strip()
        yield int(addr.rsplit(":", 1)[1])
    finally:
        subprocess.run(["docker", "rm", "-fv", cid], check=True)


@pytest.mark.skipif(os.getenv("GRT_TEST_COMPOSE") != "1", reason="requires Docker")
def test_archive_groups_and_refresh(tmp_path):
    for feed in STREAMS:
        static = feed.endswith("_static")
        folder = tmp_path / ("static" if static else "rt") / feed / "2026-11-25"
        folder.mkdir(parents=True)
        if static:
            shutil.copy(FIXTURES / "ion_static.zip", folder / "1795650297319.zip")
        else:
            shutil.copy(FIXTURES / f"{feed}.pb.gz", folder / "1795650297319.pb.gz")

    with container("redis:7.4-alpine", 6379) as port, Redis(port=port, decode_responses=True) as client:
        assert publish_once(tmp_path, client) == 7
        assert publish_once(tmp_path, client) == 0
        streams = {stream: ">" for stream, _ in STREAMS.values()}
        batches = client.xreadgroup("processor", "test", streams)
        assert {stream: len(batch) for stream, batch in batches} == {
            "grt.vp": 2,
            "grt.tu": 2,
            "grt.alerts": 1,
            "grt.static": 2,
        }
        for stream, batch in batches:
            for entry, fields in batch:
                assert deserialize(stream, fields).feed == fields["feed"]
                assert client.xack(stream, "processor", entry) == 1

    with container(
        "timescale/timescaledb:2.17.2-pg16",
        5432,
        "-e",
        "POSTGRES_PASSWORD=test",
        "-v",
        f"{ROOT}/db/migrations:/docker-entrypoint-initdb.d:ro",
    ) as port:
        for _ in range(90):
            try:
                conn = psycopg.connect(
                    host="127.0.0.1", port=port, user="postgres", password="test", autocommit=True
                )
                break
            except psycopg.OperationalError:
                time.sleep(1)
        else:
            pytest.fail("TimescaleDB startup timed out")
        with conn:
            assert refresh(tmp_path, conn) == 2
            assert refresh(tmp_path, conn) == 0
            folder = tmp_path / "static/bus_static/2026-11-25"
            changed = folder / "1795650297320.zip"
            shutil.copy(folder / "1795650297319.zip", changed)
            with ZipFile(changed, "a") as z:
                z.comment = b"second release"
            assert refresh(tmp_path, conn) == 1
            assert conn.execute(
                "SELECT feed_type,count(*) FROM static_versions GROUP BY 1 ORDER BY 1"
            ).fetchall() == [("bus_static", 2), ("ion_static", 1)]
            for table in ("routes", "stops", "trips", "stop_times", "service_days"):
                assert conn.execute(f"SELECT count(DISTINCT version_id) FROM {table}").fetchone() == (3,)
