"""Shared fixtures. Database fixtures need GRT_TEST_COMPOSE=1 (Docker) or GRT_TEST_PG_DSN."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zipfile import ZipFile

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[1]
# CI runs each group as its own step; every test lands in exactly one group.
GROUPS = {
    "property": {"test_delay_properties.py", "test_realized_rule.py"},
    "replay": {"test_processor.py", "test_replay_quality.py"},
    "contract": {"test_api_contract.py"},
}


def pytest_configure(config):
    for group in ("unit", "property", "replay", "contract"):
        config.addinivalue_line("markers", f"{group}: CI step '{group} tests'")


def pytest_collection_modifyitems(items):
    for item in items:
        name = item.path.name
        group = next((g for g, files in GROUPS.items() if name in files), "unit")
        item.add_marker(getattr(pytest.mark, group))
needs_db = pytest.mark.skipif(
    os.getenv("GRT_TEST_COMPOSE") != "1" and not os.getenv("GRT_TEST_PG_DSN"),
    reason="requires Docker (GRT_TEST_COMPOSE=1) or GRT_TEST_PG_DSN",
)
needs_redis = pytest.mark.skipif(
    os.getenv("GRT_TEST_COMPOSE") != "1" and not os.getenv("GRT_TEST_REDIS_URL"),
    reason="requires Docker (GRT_TEST_COMPOSE=1) or GRT_TEST_REDIS_URL",
)


@contextmanager
def container(image, port, *options):
    cid = subprocess.check_output(
        ["docker", "run", "-d", "-p", f"127.0.0.1::{port}", *options, image], text=True
    ).strip()
    try:
        addr = subprocess.check_output(["docker", "port", cid, str(port)], text=True).strip()
        yield int(addr.rsplit(":", 1)[1])
    finally:
        subprocess.run(["docker", "rm", "-fv", cid], check=True, capture_output=True)


@pytest.fixture
def redis():
    """An empty Redis: database 0 of GRT_TEST_REDIS_URL (flushed) or a throwaway container."""
    from redis import Redis

    url = os.getenv("GRT_TEST_REDIS_URL")
    if url:
        with Redis.from_url(url, decode_responses=True) as client:
            client.flushdb()
            yield client
        return
    with container("redis:7.4-alpine", 6379) as port, Redis(port=port, decode_responses=True) as client:
        for _ in range(50):
            try:
                client.ping()
                break
            except Exception:  # noqa: BLE001 - still starting
                time.sleep(0.1)
        yield client


@pytest.fixture(scope="session")
def pg_server():
    """A migrated TimescaleDB: the server in GRT_TEST_PG_DSN (CI service) or a throwaway container."""
    dsn = os.getenv("GRT_TEST_PG_DSN")
    if dsn:
        yield dsn
        return
    with container(
        "timescale/timescaledb:2.17.2-pg16",
        5432,
        "-e",
        "POSTGRES_PASSWORD=test",
        "-v",
        f"{ROOT}/db/migrations:/docker-entrypoint-initdb.d:ro",
    ) as port:
        dsn = f"host=127.0.0.1 port={port} user=postgres password=test dbname=postgres"
        for _ in range(90):
            try:
                with psycopg.connect(dsn) as conn:
                    conn.execute("SELECT 1 FROM realized_arrivals LIMIT 0")
                break
            except psycopg.Error:
                time.sleep(1)
        else:
            pytest.fail("TimescaleDB startup timed out")
        yield dsn


@pytest.fixture
def pg(pg_server):
    """A connection to a fresh, migrated database, dropped afterwards."""
    name = f"t_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(pg_server, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    conn = psycopg.connect(f"{pg_server} dbname={name}", autocommit=True)
    for migration in sorted((ROOT / "db/migrations").glob("*.sql")):
        conn.execute(migration.read_text())
    # 0004 adds compression policies. Their background jobs can start in this fresh database and
    # deadlock with a test's TRUNCATE on dimension_slice, so tests never run them.
    conn.execute(
        "SELECT alter_job(job_id, scheduled => false) FROM timescaledb_information.jobs"
        " WHERE job_id >= 1000"
    )
    try:
        yield conn
    finally:
        conn.close()
        with psycopg.connect(pg_server, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


def calendar_only_zip(
    path: Path,
    last_day: date,
    days: int = 14,
    stop_ids=("1", "2"),
    times=None,
    first_seq: int = 1,
    trip_id: str = "T1",
) -> Path:
    """A minimal GTFS zip: one trip whose service runs daily via calendar_dates up to last_day.

    `times` gives each stop's HH:MM:SS (values past 24:00:00 allowed); sequences start at first_seq.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    times = times or [f"23:5{i}:00" for i in range(len(stop_ids))]
    dates = [last_day - timedelta(days=n) for n in range(days)]
    with ZipFile(path, "w") as z:
        z.writestr(
            "agency.txt",
            "agency_id,agency_name,agency_url,agency_timezone\nA,Test,http://x,America/Toronto\n",
        )
        z.writestr("routes.txt", "route_id,route_short_name,route_long_name,route_type\nR,7,Test,3\n")
        z.writestr(
            "stops.txt",
            "stop_id,stop_name,stop_lat,stop_lon\n"
            + "".join(f"{s},Stop {s},43.47,-80.54\n" for s in stop_ids),
        )
        z.writestr("trips.txt", f"route_id,service_id,trip_id\nR,S,{trip_id}\n")
        z.writestr(
            "stop_times.txt",
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            + "".join(
                f"{trip_id},{t},{t},{s},{first_seq + i}\n"
                for i, (s, t) in enumerate(zip(stop_ids, times, strict=True))
            ),
        )
        z.writestr(
            "calendar_dates.txt",
            "service_id,date,exception_type\n" + "".join(f"S,{d:%Y%m%d},1\n" for d in sorted(dates)),
        )
    return path


class _Capture(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802 - http.server API
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.received.append(json.loads(body))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def webhook():
    """A local webhook URL; posted JSON bodies collect in `.received`."""
    server = HTTPServer(("127.0.0.1", 0), _Capture)
    server.received = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    server.url = f"http://127.0.0.1:{server.server_port}/hook"
    try:
        yield server
    finally:
        server.shutdown()
