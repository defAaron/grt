r"""CSV loaders for the Stage 5c harness. There is deliberately no database code here.

The two CSVs (``labels.csv`` and ``grt.csv``) come from a **restored backup, never the live
database**. The export SQL lives only in :mod:`model.eval.export`. Run it against ``grt_restore``
(docs/deploy.md §8)::

    uv run python -m model.eval.export --dsn "... dbname=grt_restore" --out-dir DIR \
        --i-know-this-is-a-backup

or print the equivalent one-line psql ``\copy`` commands (``PGTZ=UTC``) with
``python -m model.eval.export --print-sql``. Both write timestamps as ``YYYY-MM-DD HH:MM:SS+00``,
which :func:`parse_ts` reads.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from model.contracts import GrtPrediction, HeldOutArrival, LiveFeedHistory, ScheduledVisit

LABEL_COLUMNS = (
    "version_id", "trip_id", "service_date", "stop_sequence", "route_id", "stop_id", "stop_name",
    "scheduled_at", "realized_at", "observed_at", "source",
)
GRT_COLUMNS = (
    "version_id", "trip_id", "service_date", "stop_sequence", "header_timestamp", "predicted_at",
    "delay_seconds",
)

_FRACTION = re.compile(r"\.(\d+)")
_SHORT_OFFSET = re.compile(r"([+-]\d{2})$")


def parse_ts(value: str, column: str) -> datetime:
    """Parse an ISO or psql timestamp. It must carry a UTC offset (``+00``, ``+00:00`` or ``Z``)."""
    text = str(value).strip()
    if not text:
        raise ValueError(f"{column}: empty timestamp")
    norm = text.replace(" ", "T", 1)
    if norm.endswith("Z"):
        norm = norm[:-1] + "+00:00"
    norm = _SHORT_OFFSET.sub(r"\1:00", norm) if "T" in norm else norm
    norm = _FRACTION.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), norm, count=1)
    try:
        ts = datetime.fromisoformat(norm)
    except ValueError as e:
        raise ValueError(f"{column}: cannot parse timestamp {text!r}") from e
    if ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError(f"{column}: timestamp {text!r} has no UTC offset; export with PGTZ=UTC")
    return ts


def _read(path: Path | str, columns: tuple[str, ...]) -> Iterable[tuple[int, dict[str, str]]]:
    path = Path(path)
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        missing = set(columns) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        yield from enumerate(reader, start=2)


def load_labels_csv(path: Path | str) -> list[HeldOutArrival]:
    out = []
    for line, row in _read(path, LABEL_COLUMNS):
        try:
            visit = ScheduledVisit(
                version_id=int(row["version_id"]),
                trip_id=row["trip_id"],
                service_date=date.fromisoformat(row["service_date"].strip()),
                stop_sequence=int(row["stop_sequence"]),
                route_id=row["route_id"],
                stop_id=row["stop_id"],
                stop_name=row["stop_name"] or "",
                scheduled_at=parse_ts(row["scheduled_at"], "scheduled_at"),
            )
            out.append(
                HeldOutArrival(
                    visit=visit,
                    realized_at=parse_ts(row["realized_at"], "realized_at"),
                    observed_at=parse_ts(row["observed_at"], "observed_at"),
                    source=row["source"].strip(),
                )
            )
        except ValueError as e:
            raise ValueError(f"{path}:{line}: {e}") from e
    return out


def load_grt_csv(path: Path | str) -> list[GrtPrediction]:
    out = []
    for line, row in _read(path, GRT_COLUMNS):
        if not (row["delay_seconds"] or "").strip():
            continue
        try:
            out.append(
                GrtPrediction(
                    version_id=int(row["version_id"]),
                    trip_id=row["trip_id"],
                    service_date=date.fromisoformat(row["service_date"].strip()),
                    stop_sequence=int(row["stop_sequence"]),
                    header_timestamp=parse_ts(row["header_timestamp"], "header_timestamp"),
                    predicted_at=parse_ts(row["predicted_at"], "predicted_at"),
                    delay_seconds=float(row["delay_seconds"]),
                )
            )
        except ValueError as e:
            raise ValueError(f"{path}:{line}: {e}") from e
    return out


def history_from(labels: Iterable[HeldOutArrival], grt: Iterable[GrtPrediction]) -> LiveFeedHistory:
    """Every label (any source) as a live-feed observation, plus GRT's predictions."""
    return LiveFeedHistory((a.as_observation() for a in labels), grt)


__all__ = ["GRT_COLUMNS", "LABEL_COLUMNS", "history_from", "load_grt_csv", "load_labels_csv", "parse_ts"]
