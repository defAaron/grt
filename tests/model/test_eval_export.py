"""Stage 5c eval export: the export SQL checked against db/migrations, and the backup-only CLI guards.

Everything except the last test is offline: a small stdlib parser reads the migrations, and the CLI
tests replace ``psycopg.connect`` so nothing can reach a database. The last test needs CI's
disposable database (``needs_db``).
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg
import pytest

from model.eval import export
from model.eval.export import (
    default_range,
    export_csvs,
    grt_sql,
    labels_sql,
    main,
    psql_copy_command,
)
from model.eval.io import GRT_COLUMNS, LABEL_COLUMNS, load_grt_csv, load_labels_csv
from model.eval.split import load_spec
from tests.conftest import needs_db

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = sorted((ROOT / "db/migrations").glob("*.sql"))
SPEC = load_spec()
START, END = default_range(SPEC)
LABELS = labels_sql(START, END)
GRT = grt_sql(START, END, SPEC.lead_time_s, SPEC.grt_max_staleness_s)


# --- a small migration parser -----------------------------------------------------------------


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _strip_strings(sql: str) -> str:
    return re.sub(r"'[^']*'", "''", sql)


def _balanced(text: str, open_at: int) -> str:
    """The text inside the parenthesis that opens at ``text[open_at]``."""
    assert text[open_at] == "("
    depth = 0
    for i in range(open_at, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            return text[open_at + 1 : i]
    raise ValueError("unbalanced parentheses")


def _split_top(text: str) -> list[str]:
    """Split on commas outside parentheses."""
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
            continue
        depth += {"(": 1, ")": -1}.get(ch, 0)
        cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur).strip())
    return parts


def _select_list(select_sql: str) -> list[str]:
    """Items of the outermost SELECT list (``select_sql`` starts at SELECT)."""
    body = _strip_strings(select_sql)
    m = re.match(r"\s*SELECT\s", body, re.I)
    assert m, select_sql[:40]
    depth = 0
    for i in range(m.end(), len(body)):
        depth += {"(": 1, ")": -1}.get(body[i], 0)
        if depth == 0 and re.match(r"\sFROM\s", body[i : i + 6], re.I):
            return _split_top(body[m.end() : i])
    raise ValueError("no top-level FROM")


def _output_name(item: str) -> str:
    m = re.search(r"\bAS\s+(\w+)\s*$", item, re.I)
    if m:
        return m.group(1)
    m = re.fullmatch(r"(?:\w+\.)?(\w+)", item.strip())
    assert m, f"select item needs an alias: {item!r}"
    return m.group(1)


@dataclass
class Schema:
    tables: dict[str, dict[str, str]] = field(default_factory=dict)  # name -> {column: type}
    views: dict[str, list[str]] = field(default_factory=dict)  # name -> output columns, in order
    functions: dict[str, list[str]] = field(default_factory=dict)  # name -> argument types

    def relation(self, name: str) -> set[str] | None:
        if name in self.tables:
            return set(self.tables[name])
        if name in self.views:
            return set(self.views[name])
        return None


def parse_migrations(texts: list[str]) -> Schema:
    schema = Schema()
    for raw in texts:
        sql = _strip_comments(raw)
        events = []
        for m in re.finditer(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)\s*\(", sql, re.I):
            events.append((m.start(), "table", m))
        for m in re.finditer(
            r"ALTER TABLE (?:IF EXISTS )?(\w+)\s+(ADD|DROP) COLUMN (?:IF (?:NOT )?EXISTS )?(\w+)"
            r"(?:\s+(\w+))?",
            sql,
            re.I,
        ):
            events.append((m.start(), "alter", m))
        for m in re.finditer(r"CREATE (?:OR REPLACE )?VIEW (\w+) AS\s", sql, re.I):
            events.append((m.start(), "view", m))
        for m in re.finditer(r"CREATE (?:OR REPLACE )?FUNCTION (\w+)\s*\(", sql, re.I):
            events.append((m.start(), "function", m))
        for _, kind, m in sorted(events, key=lambda e: e[0]):
            if kind == "table":
                cols = {}
                for item in _split_top(_balanced(sql, m.end() - 1)):
                    words = item.split()
                    if words[0].upper() in {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}:
                        continue
                    cols[words[0]] = words[1].lower()
                schema.tables[m.group(1)] = cols
            elif kind == "alter":
                table, op, col, typ = m.groups()
                if op.upper() == "ADD":
                    schema.tables[table][col] = (typ or "").lower()
                else:
                    del schema.tables[table][col]
            elif kind == "view":
                schema.views[m.group(1)] = [_output_name(i) for i in _select_list(sql[m.end() :])]
            else:
                args = _split_top(_balanced(sql, m.end() - 1))
                schema.functions[m.group(1)] = [a.split()[-1].lower() for a in args]
    return schema


@pytest.fixture(scope="module")
def schema() -> Schema:
    return parse_migrations([p.read_text() for p in MIGRATIONS])


# --- an SQL checker against that schema -------------------------------------------------------


def aliases(sql: str) -> dict[str, str]:
    """alias -> relation, from ``FROM rel alias`` and ``JOIN rel alias``."""
    return {a: r for r, a in re.findall(r"\b(?:FROM|JOIN)\s+(\w+)\s+(\w+)", sql, re.I)}


def check_sql(sql: str, schema: Schema) -> list[str]:
    """Problems with ``sql``'s relations, qualified columns, USING keys and function calls."""
    problems = []
    body = _strip_strings(sql)
    alias_map = aliases(body)
    for rel in alias_map.values():
        if schema.relation(rel) is None:
            problems.append(f"unknown relation {rel}")
    for alias, col in re.findall(r"\b(\w+)\.(\w+)\b", body):
        rel = alias_map.get(alias)
        cols = schema.relation(rel) if rel else None
        if rel is None:
            problems.append(f"unknown alias {alias}")
        elif cols is not None and col not in cols:
            problems.append(f"{alias}.{col}: no column {col} in {rel}")
    for m in re.finditer(r"\b(\w+)\s+(\w+)\s+JOIN\s+(\w+)\s+(\w+)\s+USING\s*\(([^)]*)\)", body, re.I):
        left, right = m.group(1), m.group(3)
        for key in (k.strip() for k in m.group(5).split(",")):
            for rel in (left, right):
                if key not in (schema.relation(rel) or set()):
                    problems.append(f"USING key {key} missing from {rel}")
    for m in re.finditer(r"\b(\w+)\s*\(", body):
        name = m.group(1)
        if name in schema.functions:
            nargs = len(_split_top(_balanced(body, m.end() - 1)))
            if nargs != len(schema.functions[name]):
                problems.append(f"{name} called with {nargs} args, takes {len(schema.functions[name])}")
    return problems


# --- the parser itself ------------------------------------------------------------------------


def test_parser_reads_the_migrations(schema):
    facts = schema.tables["stop_arrival_facts"]
    assert facts["delay_seconds"] == "integer"
    assert "realized_at" not in facts  # dropped in 0002
    assert schema.tables["stop_times"]["arrival_seconds"] == "integer"
    assert schema.tables["stop_times"]["departure_seconds"] == "integer"
    assert schema.views["arrival_delays"] == [
        "service_date", "route_id", "trip_id", "stop_sequence", "stop_id", "stop_name", "scheduled_at",
        "realized_at", "source", "delay_seconds", "version_id",
    ]
    assert schema.functions["gtfs_time"] == ["date", "integer"]
    assert {"observed_at", "realized_at", "source"} <= set(schema.tables["realized_arrivals"])


# --- the export SQL against the migrations ----------------------------------------------------


@pytest.mark.parametrize("sql", [LABELS, GRT], ids=["labels", "grt"])
def test_export_sql_matches_the_migrations(sql, schema):
    assert check_sql(sql, schema) == []


def test_labels_sql_relations_and_columns(schema):
    assert aliases(LABELS) == {"d": "arrival_delays", "r": "realized_arrivals"}
    refs = re.findall(r"\b([dr])\.(\w+)", LABELS)
    assert {c for a, c in refs if a == "d"} <= set(schema.views["arrival_delays"])
    assert {c for a, c in refs if a == "r"} == {"observed_at"}
    assert re.search(r"USING \(version_id, trip_id, service_date, stop_sequence\)", LABELS)


def test_grt_sql_relations_and_columns(schema):
    assert aliases(GRT) == {"f": "stop_arrival_facts", "st": "stop_times"}
    refs = re.findall(r"\b(f|st)\.(\w+)", GRT)
    assert {c for a, c in refs if a == "f"} <= set(schema.tables["stop_arrival_facts"])
    assert "f.delay_seconds" in GRT and "realized_at" not in GRT
    assert {c for a, c in refs if a == "st"} == {"arrival_seconds", "departure_seconds"}
    calls = re.findall(r"gtfs_time\(", GRT)
    assert len(calls) == 2
    for m in re.finditer(r"gtfs_time\(", GRT):
        args = _split_top(_balanced(GRT, m.end() - 1))
        assert args == ["f.service_date", "coalesce(st.arrival_seconds, st.departure_seconds)"]


@pytest.mark.parametrize(("sql", "columns"), [(LABELS, LABEL_COLUMNS), (GRT, GRT_COLUMNS)])
def test_output_columns_match_the_loaders(sql, columns):
    assert tuple(_output_name(i) for i in _select_list(sql)) == columns


def test_frozen_window_literals():
    assert SPEC.lead_time_s == 600 and SPEC.grt_max_staleness_s == 300
    assert "- interval '900 seconds'" in GRT.split("f.header_timestamp >=")[1].split("AND")[0]
    assert "- interval '600 seconds'" in GRT.split("f.header_timestamp <=")[1]
    assert re.findall(r"interval '(\d+) seconds'", GRT) == ["900", "600"]


def test_default_range_comes_from_the_spec():
    assert (START, END) == (min(p[1] for p in SPEC.periods), SPEC.last_test_date)
    assert (START, END) == (date(2026, 11, 25), date(2026, 12, 22))
    assert f"BETWEEN '{START}' AND '{END}'" in LABELS and f"BETWEEN '{START}' AND '{END}'" in GRT


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda s: s.replace("f.delay_seconds IS", "f.delay_secs IS"), "f.delay_secs"),
        (lambda s: s.replace("f.predicted_at", "f.realized_at"), "f.realized_at"),
        (lambda s: s.replace("st.arrival_seconds", "st.arrival_time"), "st.arrival_time"),
        (lambda s: s.replace("JOIN stop_times st", "JOIN stop_time st"), "unknown relation stop_time"),
        (lambda s: s.replace("USING (version_id, trip_id, stop_sequence)",
                             "USING (version_id, trip_id, stop_seq)"), "USING key stop_seq"),
        (lambda s: s.replace("gtfs_time(f.service_date, ", "gtfs_time("), "gtfs_time called with 1"),
    ],
)
def test_checker_catches_drift(mutate, expected, schema):
    problems = check_sql(mutate(GRT), schema)
    assert any(expected in p for p in problems), problems


def test_checker_catches_label_drift(schema):
    problems = check_sql(LABELS.replace("r.observed_at", "r.seen_at"), schema)
    assert any("r.seen_at" in p for p in problems), problems


def test_checker_catches_a_dropped_column():
    texts = [p.read_text() for p in MIGRATIONS]
    texts.append("ALTER TABLE stop_arrival_facts DROP COLUMN delay_seconds;")
    problems = check_sql(GRT, parse_migrations(texts))
    assert any("f.delay_seconds" in p for p in problems), problems


@pytest.mark.parametrize(
    "call",
    [
        lambda: labels_sql("2026-11-25", END),
        lambda: labels_sql(datetime(2026, 11, 25), END),
        lambda: labels_sql(END, START),
        lambda: grt_sql(START, END, -1, 300),
        lambda: grt_sql(START, END, 600, -5),
        lambda: grt_sql(START, END, "600", 300),
        lambda: grt_sql(START, END, 600.0, 300),
        lambda: grt_sql(START, END, True, 300),
        lambda: grt_sql(END, START, 600, 300),
        lambda: psql_copy_command(LABELS, "x'; rm -rf /"),
    ],
)
def test_bad_inputs_raise(call):
    with pytest.raises((TypeError, ValueError)):
        call()


# --- export_csvs with a fake connection -------------------------------------------------------


class FakeCopy:
    def __init__(self, chunks):
        self.chunks = chunks

    def __iter__(self):
        yield from self.chunks


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, *args):
        self.conn.statements.append(sql)
        if "current_database" in sql:
            self.row = (self.conn.dbname,)
        return self

    def fetchone(self):
        return self.row

    @contextmanager
    def copy(self, sql):
        self.conn.statements.append(sql)
        if self.conn.fail_on and self.conn.fail_on in sql:
            raise RuntimeError("copy failed")
        cols = LABEL_COLUMNS if "arrival_delays" in sql else GRT_COLUMNS
        yield FakeCopy([(",".join(cols) + "\n").encode(), b"1,a\n", b"2,b\n"])


class FakeConn:
    def __init__(self, dbname="grt_restore", fail_on=None):
        self.dbname, self.fail_on, self.statements = dbname, fail_on, []
        self.closed = False

    @contextmanager
    def transaction(self):
        self.statements.append("BEGIN")
        yield
        self.statements.append("COMMIT")

    def cursor(self):
        return FakeCursor(self)

    def execute(self, sql, *args):
        return self.cursor().execute(sql, *args)

    def commit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True
        return False


def test_export_csvs_streams_read_only_utc_copies(tmp_path):
    conn = FakeConn()
    result = export_csvs(conn, tmp_path / "out", START, END, 600, 300)
    assert result == {
        "labels": {"path": str(tmp_path / "out/labels.csv"), "rows": 2},
        "grt": {"path": str(tmp_path / "out/grt.csv"), "rows": 2},
    }
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["grt.csv", "labels.csv"]
    assert conn.statements[:3] == [
        "BEGIN", "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY", "SET LOCAL TIME ZONE 'UTC'",
    ]
    assert conn.statements[3] == f"COPY ({LABELS}) TO STDOUT WITH (FORMAT csv, HEADER)"
    assert conn.statements[4] == f"COPY ({GRT}) TO STDOUT WITH (FORMAT csv, HEADER)"


@pytest.mark.parametrize("existing", ["labels.csv", "grt.csv", "grt.csv.partial"])
def test_export_csvs_never_overwrites(tmp_path, existing):
    (tmp_path / existing).write_text("keep me")
    with pytest.raises(FileExistsError):
        export_csvs(object(), tmp_path, START, END, 600, 300)  # raises before touching conn
    assert (tmp_path / existing).read_text() == "keep me"
    assert [p.name for p in tmp_path.iterdir()] == [existing]


def test_export_csvs_cleans_up_after_a_failed_copy(tmp_path):
    with pytest.raises(RuntimeError):
        export_csvs(FakeConn(fail_on="stop_arrival_facts"), tmp_path, START, END, 600, 300)
    assert list(tmp_path.iterdir()) == []


# --- CLI guards (psycopg.connect must never be reached unless faked on purpose) ---------------


@pytest.fixture
def no_connect(monkeypatch):
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("GRT_DB", raising=False)

    def boom(*args, **kwargs):
        pytest.fail("psycopg.connect must not be called")

    monkeypatch.setattr(psycopg, "connect", boom)


def test_cli_requires_dsn(no_connect, tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        main(["--out-dir", str(tmp_path), "--i-know-this-is-a-backup"])
    assert e.value.code == 2
    assert "--dsn" in capsys.readouterr().err


def test_cli_requires_out_dir(no_connect, capsys):
    with pytest.raises(SystemExit) as e:
        main(["--dsn", "dbname=grt_restore", "--i-know-this-is-a-backup"])
    assert e.value.code == 2


@pytest.mark.parametrize(
    ("dsn", "env", "message"),
    [
        ("host=localhost dbname=grt", {}, "live database"),
        ("postgresql://u@localhost:5432/grt", {}, "live database"),
        ("host=localhost dbname=grt_prod", {"POSTGRES_DB": "grt_prod"}, "live database"),
        ("host=localhost dbname=grt_live", {"GRT_DB": "grt_live"}, "live database"),
        ("host=localhost user=grt", {}, "no dbname"),
        ("postgresql://u@localhost:5432", {}, "no dbname"),
    ],
)
def test_cli_refuses_live_or_unnamed_databases(no_connect, monkeypatch, tmp_path, capsys, dsn, env, message):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    code = main(["--dsn", dsn, "--out-dir", str(tmp_path), "--i-know-this-is-a-backup"])
    assert code == 2
    assert message in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_cli_requires_confirmation(no_connect, tmp_path, capsys):
    assert main(["--dsn", "host=localhost dbname=grt_restore", "--out-dir", str(tmp_path)]) == 2
    assert "--i-know-this-is-a-backup" in capsys.readouterr().err


def test_cli_refuses_existing_output_before_connecting(no_connect, tmp_path, capsys):
    (tmp_path / "grt.csv").write_text("keep me")
    code = main(["--dsn", "dbname=grt_restore", "--out-dir", str(tmp_path), "--i-know-this-is-a-backup"])
    assert code == 2
    assert (tmp_path / "grt.csv").read_text() == "keep me"


def test_cli_print_sql_never_connects(no_connect, capsys):
    assert main(["--print-sql"]) == 0
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if line.startswith("PGTZ=UTC psql")]
    assert lines == [psql_copy_command(LABELS, "labels.csv"), psql_copy_command(GRT, "grt.csv")]
    assert all("\\copy (" in line and line.endswith("CSV HEADER\"") for line in lines)
    assert "restored backup" in out


def test_cli_refuses_when_the_server_reports_a_live_database(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("GRT_DB", raising=False)
    conn = FakeConn(dbname="grt")
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)
    code = main(["--dsn", "dbname=grt_alias", "--out-dir", str(tmp_path), "--i-know-this-is-a-backup"])
    assert code == 2
    assert "live database" in capsys.readouterr().err
    assert not any(s.startswith("COPY") for s in conn.statements)
    assert list(tmp_path.iterdir()) == []


def test_cli_exports_from_a_backup(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("GRT_DB", raising=False)
    seen = {}

    def fake_connect(dsn, **kwargs):
        seen.update(dsn=dsn, **kwargs)
        return FakeConn()

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    code = main(["--dsn", "dbname=grt_restore", "--out-dir", str(tmp_path), "--i-know-this-is-a-backup"])
    assert code == 0
    assert "default_transaction_read_only=on" in seen["options"] and "TimeZone=UTC" in seen["options"]
    out = capsys.readouterr().out
    assert '"rows": 2' in out and '"database": "grt_restore"' in out
    assert export.LIVE_DB_NAME == "grt"


# --- against CI's disposable database ---------------------------------------------------------


@needs_db
def test_export_round_trip(pg, tmp_path):
    day = date(2026, 12, 3)
    vid = pg.execute(
        "INSERT INTO static_versions (feed_type, sha256, first_seen, service_start, service_end)"
        " VALUES ('bus_static', %s, now(), '2026-11-01', '2027-04-25') RETURNING version_id",
        ("a" * 64,),
    ).fetchone()[0]
    pg.execute("INSERT INTO routes VALUES (%s, 'R', '7', 'Test', 3)", (vid,))
    pg.execute(
        "INSERT INTO stops VALUES (%s, 'S1', 'Stop 1', 43.47, -80.54), (%s, 'S2', 'Stop 2', 43.48, -80.55)",
        (vid, vid),
    )
    pg.execute("INSERT INTO trips VALUES (%s, 'T1', 'R', 'SVC')", (vid,))
    # 10:00 and 10:10 America/Toronto (EST) on 3 Dec = 15:00 and 15:10 UTC.
    pg.execute(
        "INSERT INTO stop_times VALUES (%s, 'T1', 1, 'S1', 36000, 36000), (%s, 'T1', 2, 'S2', 36600, NULL)",
        (vid, vid),
    )
    pg.execute(
        "INSERT INTO realized_arrivals VALUES"
        " (%s, 'T1', %s, 1, '2026-12-03 15:01:00+00', 'stopped_at', '2026-12-03 15:01:30+00'),"
        " (%s, 'T1', %s, 2, '2026-12-03 15:12:00+00', 'stable_dropoff', '2026-12-03 15:14:00+00')",
        (vid, day, vid, day),
    )
    facts = [  # (header_timestamp, delay_seconds): window for stop 1 is [14:45, 14:50] UTC
        ("2026-12-03 14:47:00+00", 60),  # in window
        ("2026-12-03 14:40:00+00", 30),  # too early (stale at the cutoff)
        ("2026-12-03 14:55:00+00", 90),  # too late (after the cutoff)
        ("2026-12-03 14:48:00+00", None),  # no prediction
    ]
    for i, (ts, delay) in enumerate(facts):
        pg.execute(
            "INSERT INTO stop_arrival_facts (feed_type, header_timestamp, entity_id, version_id, trip_id,"
            " stop_sequence, service_date, scheduled_at, predicted_at, delay_seconds)"
            " VALUES ('bus_tu', %s, %s, %s, 'T1', 1, %s, '2026-12-03 15:00:00+00',"
            " CASE WHEN %s::integer IS NULL THEN NULL"
            " ELSE '2026-12-03 15:00:00+00'::timestamptz + %s::integer * interval '1 second' END, %s)",
            (ts, f"e{i}", vid, day, delay, delay, delay),
        )

    result = export_csvs(pg, tmp_path, START, END, SPEC.lead_time_s, SPEC.grt_max_staleness_s)
    assert result["labels"]["rows"] == 2 and result["grt"]["rows"] == 1
    assert pg.execute("SHOW transaction_read_only").fetchone() == ("off",)  # session left as it was

    labels = load_labels_csv(tmp_path / "labels.csv")
    assert [(a.visit.stop_sequence, a.source) for a in labels] == [(1, "stopped_at"), (2, "stable_dropoff")]
    first = labels[0]
    assert first.visit.scheduled_at == datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
    assert first.realized_at == datetime(2026, 12, 3, 15, 1, tzinfo=UTC)
    assert first.observed_at == datetime(2026, 12, 3, 15, 1, 30, tzinfo=UTC)
    assert all(ts.utcoffset().total_seconds() == 0 for ts in (first.visit.scheduled_at, first.realized_at))
    assert labels[1].visit.scheduled_at == datetime(2026, 12, 3, 15, 10, tzinfo=UTC)

    (grt,) = load_grt_csv(tmp_path / "grt.csv")
    assert grt.header_timestamp == datetime(2026, 12, 3, 14, 47, tzinfo=UTC)
    assert grt.predicted_at == datetime(2026, 12, 3, 15, 1, tzinfo=UTC)
    assert grt.delay_seconds == 60.0
    assert "+00" in (tmp_path / "grt.csv").read_text().splitlines()[1]

    with pytest.raises(FileExistsError):
        export_csvs(pg, tmp_path, START, END, SPEC.lead_time_s, SPEC.grt_max_staleness_s)


def test_cli_reports_connection_errors_without_a_traceback(monkeypatch, tmp_path, capsys):
    import psycopg

    from model.eval.export import main

    def refuse_connect(*args, **kwargs):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("GRT_DB", raising=False)
    monkeypatch.setattr(psycopg, "connect", refuse_connect)
    rc = main(["--dsn", "host=127.0.0.1 dbname=grt_restore", "--out-dir", str(tmp_path),
               "--i-know-this-is-a-backup"])
    assert rc == 2
    assert "connection refused" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
