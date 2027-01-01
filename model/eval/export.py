r"""Export the Stage 5c harness CSVs (``labels.csv``, ``grt.csv``) from a **restored backup only**.

This module is the one source of the export SQL. :mod:`model.eval.io` reads what it writes.

Never point it at the live database (``grt``). Restore a dump into ``grt_restore`` first, as in
docs/deploy.md §8 (Backups and restore). This export does not stop the stack and does not change
``GRT_DB``: only create ``grt_restore``, run ``timescaledb_pre_restore()``, ``pg_restore`` and
``timescaledb_post_restore()``. The run order is in docs/stages.md ("Wed 23 Dec runbook").

There are two ways in:

* ``--docker-compose`` (the Mac): the prod stack (compose project ``grt-prod``) exposes no host
  port for Postgres, so the CLI runs ``psql`` inside the running ``timescale`` container with
  ``docker compose exec -T`` over its local socket, as docs/deploy.md §8 does, and streams CSV
  out on stdout::

      uv run grt-export-eval --docker-compose ~/grt-deploy/docker-compose.prod.yml \
          --dbname grt_restore --out-dir data/eval --i-know-this-is-a-backup

* ``--dsn``: for hosts where the restored database is reachable over the network::

      uv run grt-export-eval --dsn "host=127.0.0.1 port=5432 user=grt dbname=grt_restore" \
          --out-dir data/eval --i-know-this-is-a-backup

``--start``/``--end`` default to the frozen spec (``frozen_split.json``): the first period's start
through ``last_test_date``. The lead time and GRT staleness also come from the spec. The CLI
refuses a database name that is ``grt`` or ``$POSTGRES_DB``/``$GRT_DB`` (and a DSN without a
dbname, or ``--docker-compose`` without ``--dbname``), a server whose ``current_database()`` is one
of those, and any run without ``--i-know-this-is-a-backup``. Every session is read-only with
``TimeZone=UTC``, and it never overwrites an existing CSV.

``--print-sql`` prints copy-pasteable commands and exits without connecting. With
``--docker-compose``/``--dbname`` it prints ``set -o noclobber`` and one ``docker compose exec``
line per CSV. Without them it prints the one-line psql ``\copy`` commands (run with ``PGTZ=UTC``
and ``$BACKUP_DSN`` set to the restored copy).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from model.eval.io import GRT_COLUMNS, LABEL_COLUMNS
from model.eval.split import WalkForwardSpec, load_spec

LABELS_FILE = "labels.csv"
GRT_FILE = "grt.csv"
LIVE_DB_NAME = "grt"
COMPOSE_SERVICE = "timescale"
COMPOSE_DB_USER = "grt"
READ_ONLY_UTC_OPTIONS = "-c default_transaction_read_only=on -c TimeZone=UTC"
CHECK_SQL = (
    "SELECT current_database(), current_setting('transaction_read_only'), current_setting('TimeZone')"
)
VIA_COMPOSE = "docker compose exec"


def _check_date(value: Any, name: str) -> date:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime.date, got {type(value).__name__}")
    return value


def _check_range(start: Any, end: Any) -> tuple[date, date]:
    start, end = _check_date(start, "start"), _check_date(end, "end")
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    return start, end


def _check_seconds(value: Any, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{name} must be >= 0, got {value}")
    return value


def labels_sql(start: date, end: date) -> str:
    """Labels: ``arrival_delays`` joined to ``realized_arrivals`` for ``observed_at``."""
    start, end = _check_range(start, end)
    return f"""SELECT d.version_id, d.trip_id, d.service_date, d.stop_sequence, d.route_id, d.stop_id,
       d.stop_name, d.scheduled_at, d.realized_at, r.observed_at, d.source
FROM arrival_delays d
JOIN realized_arrivals r USING (version_id, trip_id, service_date, stop_sequence)
WHERE d.service_date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'
ORDER BY d.service_date, d.version_id, d.trip_id, d.stop_sequence"""


def grt_sql(start: date, end: date, lead_time_s: int, max_staleness_s: int) -> str:
    """GRT predictions with a snapshot in ``[scheduled - (lead + staleness), scheduled - lead]``.

    Any other row is either unavailable at the cutoff or too stale, so the harness never uses it.
    """
    start, end = _check_range(start, end)
    lead = _check_seconds(lead_time_s, "lead_time_s")
    oldest = lead + _check_seconds(max_staleness_s, "max_staleness_s")
    scheduled = "gtfs_time(f.service_date, coalesce(st.arrival_seconds, st.departure_seconds))"
    return f"""SELECT f.version_id, f.trip_id, f.service_date, f.stop_sequence, f.header_timestamp,
       f.predicted_at, f.delay_seconds
FROM stop_arrival_facts f
JOIN stop_times st USING (version_id, trip_id, stop_sequence)
WHERE f.delay_seconds IS NOT NULL
  AND f.service_date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'
  AND f.header_timestamp >= {scheduled} - interval '{oldest} seconds'
  AND f.header_timestamp <= {scheduled} - interval '{lead} seconds'
ORDER BY f.service_date, f.version_id, f.trip_id, f.stop_sequence, f.header_timestamp"""


def psql_copy_command(sql: str, out_name: str) -> str:
    """One shell line: ``PGTZ=UTC psql "$BACKUP_DSN" -c "\\copy (...) TO 'out' CSV HEADER"``."""
    if not re.fullmatch(r"[\w./-]+", out_name):
        raise ValueError(f"unsafe output file name: {out_name!r}")
    one_line = " ".join(sql.split())
    if '"' in one_line or "\\" in one_line:
        raise ValueError("sql must not contain double quotes or backslashes")
    return f"PGTZ=UTC psql \"$BACKUP_DSN\" -c \"\\copy ({one_line}) TO '{out_name}' CSV HEADER\""


def default_range(spec: WalkForwardSpec) -> tuple[date, date]:
    """The first period's start through ``last_test_date``: the train dates plus the test dates."""
    return min(first for _, first, _ in spec.periods), spec.last_test_date


def _check_and_count(path: Path, columns: tuple[str, ...]) -> int:
    """Data rows in ``path``; raises if its header is not exactly ``columns``."""
    with path.open(newline="") as f:
        reader = csv.reader(f)
        header = tuple(next(reader, ()))
        if header != columns:
            raise ValueError(f"{path}: header {header} is not {columns}")
        return sum(1 for _ in reader)


def export_csvs(
    conn: Any,
    out_dir: Path | str,
    start: date,
    end: date,
    lead_time_s: int,
    max_staleness_s: int,
) -> dict[str, dict[str, Any]]:
    """Stream both CSVs from ``conn`` (a psycopg 3 connection) in one read-only UTC transaction.

    Writes ``*.partial`` files, then links them to their final names. Raises
    :class:`FileExistsError` before running any query if a final or partial file already exists.
    """
    out_dir = Path(out_dir)
    jobs = [
        ("labels", LABELS_FILE, labels_sql(start, end), LABEL_COLUMNS),
        ("grt", GRT_FILE, grt_sql(start, end, lead_time_s, max_staleness_s), GRT_COLUMNS),
    ]
    for _, name, _, _ in jobs:
        for path in (out_dir / name, out_dir / f"{name}.partial"):
            if path.exists():
                raise FileExistsError(f"{path} already exists; refusing to overwrite it")
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    rows: dict[str, int] = {}
    try:
        with conn.transaction(), conn.cursor() as cur:
            # One snapshot for both files; read-only and UTC whatever the session defaults are.
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cur.execute("SET LOCAL TIME ZONE 'UTC'")
            for _, name, sql, columns in jobs:
                partial = out_dir / f"{name}.partial"
                with partial.open("xb") as f:
                    written.append(partial)
                    with cur.copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT csv, HEADER)") as copy:
                        for chunk in copy:
                            f.write(chunk)
                rows[name] = _check_and_count(partial, columns)
        result = {}
        for key, name, _, _ in jobs:
            partial, final = out_dir / f"{name}.partial", out_dir / name
            os.link(partial, final)  # fails rather than overwrite if final appeared meanwhile
            partial.unlink()
            result[key] = {"path": str(final), "rows": rows[name]}
        return result
    except BaseException:
        for partial in written:
            partial.unlink(missing_ok=True)
        raise


def live_db_names() -> set[str]:
    """Database names the CLI never exports from: ``grt`` and ``$POSTGRES_DB``/``$GRT_DB`` if set."""
    names = {LIVE_DB_NAME}
    for var in ("POSTGRES_DB", "GRT_DB"):
        value = os.environ.get(var, "").strip()
        if value:
            names.add(value)
    return names


class ExportRefused(Exception):
    """A guard refused the export; the CLI reports it as ``refusing: ...`` with exit code 2."""


def copy_statement(sql: str) -> str:
    """``COPY (<sql on one line>) TO STDOUT WITH (FORMAT csv, HEADER)``."""
    return f"COPY ({' '.join(sql.split())}) TO STDOUT WITH (FORMAT csv, HEADER)"


def compose_psql_argv(
    compose_file: Path | str,
    dbname: str,
    *,
    service: str = COMPOSE_SERVICE,
    db_user: str = COMPOSE_DB_USER,
    docker: str = "docker",
) -> list[str]:
    """``docker compose exec -T`` argv for read-only, UTC ``psql`` in ``service`` on ``dbname``.

    Append ``-c <sql>`` (and any output flags). ``PGOPTIONS`` makes the server session read-only
    and UTC; ``PGTZ`` does the same for psql. Run it as a list argv, never through a shell.
    """
    return [
        docker, "compose", "-f", str(compose_file), "exec", "-T",
        "-e", "PGTZ=UTC", "-e", f"PGOPTIONS={READ_ONLY_UTC_OPTIONS}",
        service, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", db_user, "-d", dbname,
    ]


def _jobs(
    start: date, end: date, lead_time_s: int, max_staleness_s: int
) -> list[tuple[str, str, str, tuple[str, ...]]]:
    """``(key, file name, sql, columns)`` for labels, then grt."""
    return [
        ("labels", LABELS_FILE, labels_sql(start, end), LABEL_COLUMNS),
        ("grt", GRT_FILE, grt_sql(start, end, lead_time_s, max_staleness_s), GRT_COLUMNS),
    ]


def compose_print_lines(
    compose_file: Path | str,
    dbname: str,
    start: date,
    end: date,
    lead_time_s: int,
    max_staleness_s: int,
    *,
    out_dir: Path | str | None = None,
    service: str = COMPOSE_SERVICE,
    db_user: str = COMPOSE_DB_USER,
) -> list[str]:
    """``set -o noclobber``, then one ``docker compose ... exec ... > <file>`` shell line per CSV.

    Works in zsh and bash; with noclobber, ``>`` refuses to overwrite an existing file. Every
    argument is quoted with :func:`shlex.quote`. No comment lines: interactive zsh doesn't take them.
    """
    base = compose_psql_argv(compose_file, dbname, service=service, db_user=db_user)
    lines = ["set -o noclobber"]
    for _, name, sql, _ in _jobs(start, end, lead_time_s, max_staleness_s):
        out = str(Path(out_dir) / name) if out_dir is not None else name
        lines.append(f"{shlex.join([*base, '-c', copy_statement(sql)])} > {shlex.quote(out)}")
    return lines


def _check_compose_session(argv: list[str], dbname: str, live: set[str]) -> str:
    """Run :data:`CHECK_SQL`; return ``current_database()`` or raise :class:`ExportRefused`."""
    proc = subprocess.run(
        [*argv, "-tA", "-F", "|", "-c", CHECK_SQL],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"psql session check exited {proc.returncode}: {proc.stderr.strip()}")
    fields = proc.stdout.strip().split("|")
    if len(fields) != 3:
        raise ExportRefused(f"unexpected session check output {proc.stdout.strip()!r}")
    current, read_only, tz = fields
    if current in live:
        raise ExportRefused(f"connected database {current!r} is a live database name; use a restored copy")
    if current != dbname:
        raise ExportRefused(f"connected database {current!r} is not --dbname {dbname!r}")
    if read_only != "on":
        raise ExportRefused(f"session is not read-only (transaction_read_only={read_only!r})")
    if tz != "UTC":
        raise ExportRefused(f"session TimeZone is {tz!r}, not 'UTC'")
    return current


def export_csvs_via_compose(
    compose_file: Path | str,
    dbname: str,
    out_dir: Path | str,
    start: date,
    end: date,
    lead_time_s: int,
    max_staleness_s: int,
    *,
    service: str = COMPOSE_SERVICE,
    db_user: str = COMPOSE_DB_USER,
    docker: str = "docker",
) -> dict[str, Any]:
    """Stream both CSVs from ``psql`` inside the running compose ``service`` (``docker compose exec``).

    Never stops or restarts anything and never touches the live database. Raises
    :class:`ExportRefused` before any subprocess if ``dbname`` is empty or a live name, the compose
    file is missing, a final or partial CSV already exists, or ``docker`` is not on PATH. A check
    session must then report ``current_database() == dbname`` (not a live name),
    ``transaction_read_only = on`` and ``TimeZone = UTC``, or nothing is written.

    The two COPYs run as two separate read-only sessions, not one snapshot. That is fine because
    ``grt_restore`` is a static restored copy; the ``--dsn`` path (:func:`export_csvs`) keeps its
    single snapshot.

    Each COPY streams into ``<name>.partial`` (opened ``"xb"``) and its header is checked. Only
    after both succeed are the partials linked to their final names (never overwriting). On any
    failure the partials written so far are removed and no final file is left.
    Returns ``{"database": ..., "labels": {"path", "rows"}, "grt": {"path", "rows"}}``.
    """
    out_dir = Path(out_dir)
    compose_file = Path(compose_file).expanduser()
    live = live_db_names()
    jobs = _jobs(start, end, lead_time_s, max_staleness_s)
    if not dbname:
        raise ExportRefused("--dbname is required with --docker-compose, e.g. --dbname grt_restore")
    if dbname in live:
        raise ExportRefused(
            f"dbname {dbname!r} is a live database name ({sorted(live)}); use a restored copy"
        )
    if not compose_file.is_file():
        raise ExportRefused(f"compose file {compose_file} does not exist")
    for _, name, _, _ in jobs:
        for path in (out_dir / name, out_dir / f"{name}.partial"):
            if path.exists():
                raise ExportRefused(f"{path} already exists; never overwriting")
    docker_path = shutil.which(docker)
    if docker_path is None:
        raise ExportRefused(f"{docker!r} is not on PATH")

    argv = compose_psql_argv(compose_file, dbname, service=service, db_user=db_user, docker=docker_path)
    current = _check_compose_session(argv, dbname, live)

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    linked: list[Path] = []
    rows: dict[str, int] = {}
    try:
        for _, name, sql, columns in jobs:
            partial = out_dir / f"{name}.partial"
            with partial.open("xb") as f:
                written.append(partial)
                proc = subprocess.run(
                    [*argv, "-c", copy_statement(sql)],
                    stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.PIPE, check=False,
                )
            if proc.returncode != 0:
                stderr = proc.stderr.decode(errors="replace").strip()
                raise RuntimeError(f"psql COPY for {name} exited {proc.returncode}: {stderr}")
            rows[name] = _check_and_count(partial, columns)
        result: dict[str, Any] = {"database": current}
        for key, name, _, _ in jobs:
            partial, final = out_dir / f"{name}.partial", out_dir / name
            os.link(partial, final)  # fails rather than overwrite if final appeared meanwhile
            linked.append(final)
            result[key] = {"path": str(final), "rows": rows[name]}
        for partial in written:
            partial.unlink()
        return result
    except BaseException:
        for path in (*written, *linked):  # only files this call created
            path.unlink(missing_ok=True)
        raise


def _refuse(message: str) -> int:
    print(f"grt-export-eval: refusing: {message}", file=sys.stderr)
    return 2


def _main_compose(
    parser: argparse.ArgumentParser, args: argparse.Namespace, lead: int, staleness: int
) -> int:
    """``--docker-compose``: print the fallback shell lines, or export via ``docker compose exec``."""
    dbname = (args.dbname or "").strip()
    live = live_db_names()
    if not dbname:
        return _refuse("--docker-compose needs --dbname naming the restored database, e.g. grt_restore")
    if dbname in live:
        return _refuse(f"dbname {dbname!r} is a live database name ({sorted(live)}); use a restored copy")
    compose_file = Path(args.compose_file).expanduser()

    if args.print_sql:
        for line in compose_print_lines(
            compose_file, dbname, args.start, args.end, lead, staleness,
            out_dir=args.out_dir, service=args.service, db_user=args.db_user,
        ):
            print(line)
        return 0

    if args.out_dir is None:
        parser.error("--out-dir is required")
    if not args.confirmed:
        return _refuse("pass --i-know-this-is-a-backup to confirm --dbname is a restored backup")
    try:
        result = export_csvs_via_compose(
            compose_file, dbname, args.out_dir, args.start, args.end, lead, staleness,
            service=args.service, db_user=args.db_user,
        )
    except ExportRefused as e:
        return _refuse(str(e))
    except (OSError, RuntimeError, ValueError) as e:
        print(f"grt-export-eval: {e}", file=sys.stderr)
        return 2
    print(json.dumps({
        "database": result["database"],
        "start": args.start.isoformat(),
        "end": args.end.isoformat(),
        "lead_time_s": lead,
        "max_staleness_s": staleness,
        "labels": result["labels"],
        "grt": result["grt"],
        "via": VIA_COMPOSE,
    }, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    spec = load_spec()
    default_start, default_end = default_range(spec)
    parser = argparse.ArgumentParser(
        prog="grt-export-eval",
        description="Export labels.csv and grt.csv for the Stage 5c harness from a RESTORED BACKUP "
        "(e.g. grt_restore, docs/deploy.md §8). Never the live database. On the Mac (no host port "
        "for Postgres) use --docker-compose with --dbname; use --dsn where the restored database "
        "is reachable. Neither stops the stack nor changes GRT_DB. Run order: docs/stages.md "
        "'Wed 23 Dec runbook'.",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--dsn", help="libpq DSN of the restored backup; must name its dbname")
    source.add_argument("--docker-compose", dest="compose_file", metavar="FILE",
                        help="compose file of the running stack (e.g. "
                        "~/grt-deploy/docker-compose.prod.yml); runs psql inside the container "
                        "with 'docker compose exec -T' and streams CSV out on stdout")
    parser.add_argument("--dbname", metavar="NAME",
                        help="restored database inside the container, e.g. grt_restore "
                        "(required with --docker-compose; never grt, $POSTGRES_DB or $GRT_DB)")
    parser.add_argument("--service", metavar="NAME", default=COMPOSE_SERVICE,
                        help=f"compose service running Postgres (default {COMPOSE_SERVICE})")
    parser.add_argument("--db-user", metavar="NAME", default=COMPOSE_DB_USER,
                        help=f"psql user inside the container (default {COMPOSE_DB_USER})")
    parser.add_argument("--out-dir", type=Path, help="directory for labels.csv and grt.csv")
    parser.add_argument("--start", type=date.fromisoformat, default=default_start,
                        help=f"first service_date (default {default_start})")
    parser.add_argument("--end", type=date.fromisoformat, default=default_end,
                        help=f"last service_date (default {default_end})")
    parser.add_argument("--i-know-this-is-a-backup", dest="confirmed", action="store_true",
                        help="confirm the DSN or --dbname points at a restored backup, not the live "
                        "database")
    parser.add_argument("--print-sql", action="store_true",
                        help="print the psql \\copy one-liners (or, with --docker-compose and "
                        "--dbname, 'set -o noclobber' and docker compose exec lines) and exit "
                        "without connecting")
    args = parser.parse_args(argv)
    if args.end < args.start:
        parser.error(f"--end {args.end} is before --start {args.start}")
    lead, staleness = spec.lead_time_s, spec.grt_max_staleness_s

    if args.compose_file is not None:
        return _main_compose(parser, args, lead, staleness)
    if args.dbname is not None:
        parser.error("--dbname goes with --docker-compose; with --dsn, name the dbname in the DSN")

    if args.print_sql:
        print("# Run against a restored backup only (docs/deploy.md §8). PGTZ=UTC makes psql write")
        print("# UTC timestamps; each command must stay on one line.")
        print(psql_copy_command(labels_sql(args.start, args.end), LABELS_FILE))
        print(psql_copy_command(grt_sql(args.start, args.end, lead, staleness), GRT_FILE))
        return 0

    if not args.dsn:
        parser.error("--dsn or --docker-compose is required (there is no environment default)")
    if args.out_dir is None:
        parser.error("--out-dir is required")

    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    try:
        dbname = (conninfo_to_dict(args.dsn).get("dbname") or "").strip()
    except psycopg.ProgrammingError as e:
        return _refuse(f"cannot parse --dsn: {e}")
    live = live_db_names()
    if not dbname:
        return _refuse("--dsn has no dbname; name the restored database, e.g. dbname=grt_restore")
    if dbname in live:
        return _refuse(f"dbname {dbname!r} is a live database name ({sorted(live)}); use a restored copy")
    if not args.confirmed:
        return _refuse("pass --i-know-this-is-a-backup to confirm the DSN is a restored backup")
    for name in (LABELS_FILE, GRT_FILE):
        if (args.out_dir / name).exists():
            return _refuse(f"{args.out_dir / name} already exists; never overwriting")

    try:
        with psycopg.connect(
            args.dsn, options="-c default_transaction_read_only=on -c TimeZone=UTC"
        ) as conn:
            current = conn.execute("SELECT current_database()").fetchone()[0]
            conn.commit()
            if current in live:
                return _refuse(f"connected database {current!r} is a live database name; use a restored copy")
            result = export_csvs(conn, args.out_dir, args.start, args.end, lead, staleness)
    except (psycopg.Error, OSError, ValueError) as e:
        print(f"grt-export-eval: {e}", file=sys.stderr)
        return 2
    print(json.dumps({
        "database": current,
        "start": args.start.isoformat(),
        "end": args.end.isoformat(),
        "lead_time_s": lead,
        "max_staleness_s": staleness,
        **result,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
