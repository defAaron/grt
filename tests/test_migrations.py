"""GRT_TEST_COMPOSE=1 runs the migration test in a disposable Compose project."""

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.getenv("GRT_TEST_COMPOSE") != "1", reason="requires Docker Compose")
def test_fresh_timescale_and_replay(tmp_path):
    project = f"grt-test-{uuid.uuid4().hex}"
    shutil.copy(ROOT / "docker-compose.yml", tmp_path)
    shutil.copy(ROOT / ".env.example", tmp_path / ".env")
    shutil.copytree(ROOT / "db/migrations", tmp_path / "db/migrations")
    compose = ["docker", "compose", "-p", project]
    try:
        subprocess.run(
            [*compose, "run", "-d", "--no-deps", "--name", project, "timescale"], cwd=tmp_path, check=True
        )
        for _ in range(90):
            ready = subprocess.run(
                ["docker", "exec", project, "pg_isready", "-h", "127.0.0.1"], capture_output=True
            )
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            pytest.fail(subprocess.check_output(["docker", "logs", project], text=True))
        sql = """
        SELECT count(*) FROM timescaledb_information.hypertables
        WHERE hypertable_name IN ('trip_updates','vehicle_positions','stop_arrival_facts');
        INSERT INTO trip_updates(feed_type, header_timestamp, entity_id, stop_updates)
        VALUES ('bus_tu',to_timestamp(123),'1','[]');
        INSERT INTO trip_updates(feed_type, header_timestamp, entity_id, stop_updates)
        VALUES ('bus_tu',to_timestamp(123),'1','[1]')
        ON CONFLICT (feed_type,header_timestamp,entity_id) DO UPDATE SET stop_updates=excluded.stop_updates;
        SELECT stop_updates FROM trip_updates;
        """
        result = subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                project,
                "psql",
                "-XAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "grt",
                "-d",
                "grt",
            ],
            input=sql,
            capture_output=True,
            check=True,
            text=True,
        )
        assert result.stdout.splitlines() == ["3", "[1]"]
    finally:
        subprocess.run([*compose, "down", "--volumes", "--remove-orphans"], cwd=tmp_path, check=True)
