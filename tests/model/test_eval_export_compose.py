"""Stage 5c eval export via ``docker compose exec``: argv, guards and streaming, all offline.

A fake ``docker`` executable (a Python script in ``tmp_path``, first on PATH) records its argv and
prints canned synthetic CSV. Real docker, Postgres and Redis are never touched.
"""

from __future__ import annotations

import json
import os
import shlex
import stat
import sys
from pathlib import Path

import psycopg
import pytest

from model.eval import export
from model.eval.export import (
    CHECK_SQL,
    ExportRefused,
    compose_psql_argv,
    copy_statement,
    default_range,
    export_csvs_via_compose,
    grt_sql,
    labels_sql,
    main,
    psql_copy_command,
)
from model.eval.io import GRT_COLUMNS, LABEL_COLUMNS
from model.eval.split import load_spec

SPEC = load_spec()
START, END = default_range(SPEC)
LEAD, STALE = SPEC.lead_time_s, SPEC.grt_max_staleness_s
LABELS = labels_sql(START, END)
GRT = grt_sql(START, END, LEAD, STALE)
READ_ONLY = "PGOPTIONS=-c default_transaction_read_only=on -c TimeZone=UTC"

FAKE_DOCKER = r'''#!{python}
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a") as log:
    log.write(json.dumps(argv) + "\n")
sql = argv[argv.index("-c") + 1]
if sql.startswith("SELECT current_database()"):
    sys.stdout.write(os.environ.get("FAKE_CHECK", "grt_restore|on|UTC") + "\n")
    sys.exit(0)
kind = "labels" if "arrival_delays" in sql else "grt"
if os.environ.get("FAKE_FAIL_ON") == kind:
    sys.stdout.write("partial,output\n")
    sys.stderr.write("ERROR:  synthetic failure on " + kind + "\n")
    sys.exit(3)
header = os.environ["FAKE_LABELS_HEADER" if kind == "labels" else "FAKE_GRT_HEADER"]
if os.environ.get("FAKE_BAD_HEADER") == kind:
    header = "wrong,header"
rows = int(os.environ.get("FAKE_LABELS_ROWS" if kind == "labels" else "FAKE_GRT_ROWS", "2"))
sys.stdout.write(header + "\n")
for i in range(rows):
    sys.stdout.write(str(i) + ",x\n")
'''


class FakeDocker:
    def __init__(self, bin_dir: Path, log: Path):
        self.bin_dir, self.log = bin_dir, log

    @property
    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("GRT_DB", raising=False)

    def boom(*args, **kwargs):
        pytest.fail("psycopg.connect must not be called")

    monkeypatch.setattr(psycopg, "connect", boom)


@pytest.fixture
def fake_docker(tmp_path, monkeypatch, clean_env):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "docker"
    script.write_text(FAKE_DOCKER.replace("{python}", sys.executable))
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    log = tmp_path / "docker-calls.jsonl"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_DOCKER_LOG", str(log))
    monkeypatch.setenv("FAKE_LABELS_HEADER", ",".join(LABEL_COLUMNS))
    monkeypatch.setenv("FAKE_GRT_HEADER", ",".join(GRT_COLUMNS))
    for var in ("FAKE_CHECK", "FAKE_FAIL_ON", "FAKE_BAD_HEADER"):
        monkeypatch.delenv(var, raising=False)
    return FakeDocker(bin_dir, log)


@pytest.fixture
def compose_file(tmp_path):
    path = tmp_path / "deploy" / "docker-compose.prod.yml"
    path.parent.mkdir()
    path.write_text("services: {}\n")
    return path


def _cli(compose_file, out_dir, *extra):
    return ["--docker-compose", str(compose_file), "--out-dir", str(out_dir), *extra]


FULL = ("--dbname", "grt_restore", "--i-know-this-is-a-backup")


# --- argv -------------------------------------------------------------------------------------


def test_argv_is_exactly_the_contract():
    assert compose_psql_argv("/d/c.yml", "grt_restore") == [
        "docker", "compose", "-f", "/d/c.yml", "exec", "-T", "-e", "PGTZ=UTC", "-e", READ_ONLY,
        "timescale", "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "grt", "-d", "grt_restore",
    ]
    argv = compose_psql_argv("/d/c.yml", "r2", service="db", db_user="me", docker="/x/docker")
    assert argv[0] == "/x/docker" and argv[argv.index("-U") + 1] == "me"
    assert argv[argv.index("psql") - 1] == "db" and argv[-2:] == ["-d", "r2"]


def test_copy_statement_is_one_line():
    stmt = copy_statement(LABELS)
    assert "\n" not in stmt
    assert stmt.startswith("COPY (SELECT ") and stmt.endswith(") TO STDOUT WITH (FORMAT csv, HEADER)")


def test_subprocess_gets_a_list_and_no_shell(fake_docker, compose_file, tmp_path, monkeypatch):
    seen = []
    real_run = export.subprocess.run

    def spy(args, **kwargs):
        seen.append((args, kwargs))
        return real_run(args, **kwargs)

    monkeypatch.setattr(export.subprocess, "run", spy)
    export_csvs_via_compose(compose_file, "grt_restore", tmp_path / "out", START, END, LEAD, STALE)
    assert len(seen) == 3
    for args, kwargs in seen:
        assert isinstance(args, list) and not kwargs.get("shell", False)


# --- a successful run -------------------------------------------------------------------------


def test_cli_exports_via_compose(fake_docker, compose_file, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_LABELS_ROWS", "3")
    monkeypatch.setenv("FAKE_GRT_ROWS", "5")
    out = tmp_path / "eval"
    assert main(_cli(compose_file, out, *FULL)) == 0

    summary = json.loads(capsys.readouterr().out)
    assert summary == {
        "database": "grt_restore",
        "start": START.isoformat(),
        "end": END.isoformat(),
        "lead_time_s": LEAD,
        "max_staleness_s": STALE,
        "labels": {"path": str(out / "labels.csv"), "rows": 3},
        "grt": {"path": str(out / "grt.csv"), "rows": 5},
        "via": "docker compose exec",
    }
    assert sorted(p.name for p in out.iterdir()) == ["grt.csv", "labels.csv"]
    assert (out / "labels.csv").read_text().splitlines()[0] == ",".join(LABEL_COLUMNS)
    assert (out / "grt.csv").read_text().splitlines()[0] == ",".join(GRT_COLUMNS)

    calls = fake_docker.calls
    base = compose_psql_argv(compose_file, "grt_restore", docker=str(fake_docker.bin_dir / "docker"))
    assert len(calls) == 3
    for call in calls:
        assert call[: len(base) - 1] == base[1:]  # argv[0] (the binary) is not in sys.argv[1:]
    assert calls[0][len(base) - 1 :] == ["-tA", "-F", "|", "-c", CHECK_SQL]
    assert calls[1][len(base) - 1 :] == ["-c", copy_statement(LABELS)]
    assert calls[2][len(base) - 1 :] == ["-c", copy_statement(GRT)]


def test_service_and_user_flags_reach_the_argv(fake_docker, compose_file, tmp_path):
    assert main(_cli(compose_file, tmp_path / "o", *FULL, "--service", "pg", "--db-user", "reader")) == 0
    for call in fake_docker.calls:
        assert call[call.index("psql") - 1] == "pg"
        assert call[call.index("-U") + 1] == "reader"


# --- refusals before any subprocess -----------------------------------------------------------


@pytest.mark.parametrize(
    ("dbname", "env"),
    [("grt", {}), ("grt_prod", {"POSTGRES_DB": "grt_prod"}), ("grt_live", {"GRT_DB": "grt_live"})],
)
def test_cli_refuses_live_dbname(fake_docker, compose_file, tmp_path, monkeypatch, capsys, dbname, env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    out = tmp_path / "out"
    code = main(_cli(compose_file, out, "--dbname", dbname, "--i-know-this-is-a-backup"))
    assert code == 2
    assert "refusing" in (err := capsys.readouterr().err) and "live database" in err
    assert fake_docker.calls == [] and not out.exists()


def test_cli_refuses_missing_dbname(fake_docker, compose_file, tmp_path, capsys):
    assert main(_cli(compose_file, tmp_path / "out", "--i-know-this-is-a-backup")) == 2
    assert "refusing" in (err := capsys.readouterr().err) and "--dbname" in err
    assert fake_docker.calls == []


def test_cli_refuses_without_confirmation(fake_docker, compose_file, tmp_path, capsys):
    assert main(_cli(compose_file, tmp_path / "out", "--dbname", "grt_restore")) == 2
    assert "--i-know-this-is-a-backup" in capsys.readouterr().err
    assert fake_docker.calls == []


def test_cli_rejects_dsn_with_docker_compose(fake_docker, compose_file, tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        main([*_cli(compose_file, tmp_path / "out", *FULL), "--dsn", "dbname=grt_restore"])
    assert e.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err
    assert fake_docker.calls == []


def test_cli_rejects_dbname_without_docker_compose(clean_env, tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["--dsn", "dbname=grt_restore", "--dbname", "grt_restore", "--out-dir", str(tmp_path)])
    assert e.value.code == 2


@pytest.mark.parametrize("existing", ["labels.csv", "grt.csv", "labels.csv.partial", "grt.csv.partial"])
def test_cli_refuses_existing_output(fake_docker, compose_file, tmp_path, capsys, existing):
    out = tmp_path / "out"
    out.mkdir()
    (out / existing).write_text("keep me")
    assert main(_cli(compose_file, out, *FULL)) == 2
    assert "already exists" in capsys.readouterr().err
    assert [p.name for p in out.iterdir()] == [existing]
    assert (out / existing).read_text() == "keep me"
    assert fake_docker.calls == []


def test_cli_refuses_missing_compose_file(fake_docker, tmp_path, capsys):
    assert main(_cli(tmp_path / "nope.yml", tmp_path / "out", *FULL)) == 2
    assert "does not exist" in capsys.readouterr().err
    assert fake_docker.calls == [] and not (tmp_path / "out").exists()


def test_cli_refuses_when_docker_is_not_on_path(fake_docker, compose_file, tmp_path, monkeypatch, capsys):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert main(_cli(compose_file, tmp_path / "out", *FULL)) == 2
    assert "not on PATH" in capsys.readouterr().err
    assert fake_docker.calls == [] and not (tmp_path / "out").exists()


# --- refusals from the session check ----------------------------------------------------------


@pytest.mark.parametrize(
    ("check", "message"),
    [
        ("grt|on|UTC", "live database"),
        ("grt_other|on|UTC", "is not --dbname"),
        ("grt_restore|off|UTC", "not read-only"),
        ("grt_restore|on|America/Toronto", "TimeZone"),
        ("garbage", "unexpected"),
    ],
)
def test_cli_refuses_a_bad_session(fake_docker, compose_file, tmp_path, monkeypatch, capsys, check, message):
    monkeypatch.setenv("FAKE_CHECK", check)
    out = tmp_path / "out"
    assert main(_cli(compose_file, out, *FULL)) == 2
    err = capsys.readouterr().err
    assert "refusing" in err and message in err
    assert len(fake_docker.calls) == 1  # only the check ran; no COPY
    assert not out.exists()


def test_function_raises_refusal_for_a_live_session(fake_docker, compose_file, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CHECK", "grt|on|UTC")
    with pytest.raises(ExportRefused):
        export_csvs_via_compose(compose_file, "grt_restore", tmp_path / "o", START, END, LEAD, STALE)


# --- failures mid-export ----------------------------------------------------------------------


def test_failed_second_copy_leaves_nothing(fake_docker, compose_file, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_FAIL_ON", "grt")
    out = tmp_path / "out"
    assert main(_cli(compose_file, out, *FULL)) == 2
    err = capsys.readouterr().err
    assert "synthetic failure on grt" in err and "exited 3" in err
    assert len(fake_docker.calls) == 3
    assert list(out.iterdir()) == []


@pytest.mark.parametrize("kind", ["labels", "grt"])
def test_wrong_header_leaves_nothing(fake_docker, compose_file, tmp_path, monkeypatch, capsys, kind):
    monkeypatch.setenv("FAKE_BAD_HEADER", kind)
    out = tmp_path / "out"
    assert main(_cli(compose_file, out, *FULL)) == 2
    assert "header" in capsys.readouterr().err
    assert list(out.iterdir()) == []


# --- --print-sql --docker-compose -------------------------------------------------------------


def test_print_sql_compose_lines(fake_docker, capsys):
    code = main(["--print-sql", "--docker-compose", "/deploy/docker-compose.prod.yml",
                 "--dbname", "grt_restore", "--out-dir", "data/eval"])
    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "set -o noclobber"
    assert len(lines) == 3
    for line, out_name, sql in zip(lines[1:], ["labels.csv", "grt.csv"], [LABELS, GRT], strict=True):
        assert line.endswith(f"> data/eval/{out_name}")
        words = shlex.split(line)
        assert words[-2:] == [">", f"data/eval/{out_name}"]
        assert words[:-2] == [
            *compose_psql_argv("/deploy/docker-compose.prod.yml", "grt_restore"), "-c", copy_statement(sql),
        ]
        assert READ_ONLY in words and "default_transaction_read_only=on" in line
        assert "-d grt_restore" in line
        assert "COPY (" in line and "TO STDOUT WITH (FORMAT csv, HEADER)" in line
    assert fake_docker.calls == []


def test_print_sql_compose_bare_names_and_flags(fake_docker, capsys):
    code = main(["--print-sql", "--docker-compose", "c.yml", "--dbname", "grt_restore",
                 "--service", "pg", "--db-user", "reader"])
    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert [shlex.split(line)[-1] for line in lines[1:]] == ["labels.csv", "grt.csv"]
    words = shlex.split(lines[1])
    assert words[words.index("psql") - 1] == "pg" and words[words.index("-U") + 1] == "reader"


@pytest.mark.parametrize(("dbname", "env"), [("grt", {}), ("grt_live", {"GRT_DB": "grt_live"})])
def test_print_sql_compose_refuses_live_dbname(fake_docker, monkeypatch, capsys, dbname, env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert main(["--print-sql", "--docker-compose", "c.yml", "--dbname", dbname]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "live database" in captured.err


def test_plain_print_sql_is_unchanged(clean_env, capsys):
    assert main(["--print-sql"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "# Run against a restored backup only (docs/deploy.md §8). PGTZ=UTC makes psql write",
        "# UTC timestamps; each command must stay on one line.",
        psql_copy_command(LABELS, "labels.csv"),
        psql_copy_command(GRT, "grt.csv"),
    ]
