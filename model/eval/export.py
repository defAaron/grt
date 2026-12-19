r"""Export the Stage 5c harness CSVs (``labels.csv``, ``grt.csv``) from a **restored backup only**.

This module is the one source of the export SQL. :mod:`model.eval.io` reads what it writes.

Never point it at the live database. Restore a dump into ``grt_restore`` first, as in
docs/deploy.md §8 (Backups and restore), but you don't need to stop the stack or switch
``GRT_DB``: only create ``grt_restore``, run ``timescaledb_pre_restore()``, ``pg_restore`` and
``timescaledb_post_restore()``. Then run::

    uv run python -m model.eval.export --dsn "host=127.0.0.1 port=5432 user=grt dbname=grt_restore" \
        --out-dir data/eval --i-know-this-is-a-backup

``--start``/``--end`` default to the frozen spec (``frozen_split.json``): the first period's start
through ``last_test_date``. The lead time and GRT staleness also come from the spec. The CLI
refuses a DSN without a dbname, one naming ``grt`` or ``$POSTGRES_DB``/``$GRT_DB``, a server whose
``current_database()`` is one of those, and any run without ``--i-know-this-is-a-backup``. It
connects read-only with ``TimeZone=UTC`` and never overwrites an existing CSV.

``--print-sql`` prints the equivalent one-line psql ``\copy`` commands (run with ``PGTZ=UTC`` and
``$BACKUP_DSN`` set to the restored copy) and exits without connecting.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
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


def _refuse(message: str) -> int:
    print(f"grt-export-eval: refusing: {message}", file=sys.stderr)
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    spec = load_spec()
    default_start, default_end = default_range(spec)
    parser = argparse.ArgumentParser(
        prog="grt-export-eval",
        description="Export labels.csv and grt.csv for the Stage 5c harness from a RESTORED BACKUP "
        "(e.g. grt_restore, docs/deploy.md §8). Never the live database.",
    )
    parser.add_argument("--dsn", help="libpq DSN of the restored backup; must name its dbname")
    parser.add_argument("--out-dir", type=Path, help="directory for labels.csv and grt.csv")
    parser.add_argument("--start", type=date.fromisoformat, default=default_start,
                        help=f"first service_date (default {default_start})")
    parser.add_argument("--end", type=date.fromisoformat, default=default_end,
                        help=f"last service_date (default {default_end})")
    parser.add_argument("--i-know-this-is-a-backup", dest="confirmed", action="store_true",
                        help="confirm the DSN points at a restored backup, not the live database")
    parser.add_argument("--print-sql", action="store_true",
                        help="print the psql \\copy one-liners and exit without connecting")
    args = parser.parse_args(argv)
    if args.end < args.start:
        parser.error(f"--end {args.end} is before --start {args.start}")
    lead, staleness = spec.lead_time_s, spec.grt_max_staleness_s

    if args.print_sql:
        print("# Run against a restored backup only (docs/deploy.md §8). PGTZ=UTC makes psql write")
        print("# UTC timestamps; each command must stay on one line.")
        print(psql_copy_command(labels_sql(args.start, args.end), LABELS_FILE))
        print(psql_copy_command(grt_sql(args.start, args.end, lead, staleness), GRT_FILE))
        return 0

    if not args.dsn:
        parser.error("--dsn is required (there is no environment default)")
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
