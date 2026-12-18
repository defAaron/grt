r"""CSV loaders for the Stage 5c harness. There is deliberately no database code here.

Export the two CSVs with psql from a **restored backup or a copy, never the live database**.
Bound both by the same service_date range (the train dates plus the test dates). ``PGTZ=UTC``
makes psql write timestamps as ``YYYY-MM-DD HH:MM:SS+00``, which the loaders read. Each
``\copy`` must stay on one line; it is wrapped here for reading only.

Labels (``arrival_delays`` joined to ``realized_arrivals`` for ``observed_at``)::

    PGTZ=UTC psql "$BACKUP_DSN" -c "\copy (SELECT d.version_id, d.trip_id, d.service_date,
      d.stop_sequence, d.route_id, d.stop_id, d.stop_name, d.scheduled_at, d.realized_at,
      r.observed_at, d.source FROM arrival_delays d JOIN realized_arrivals r
      USING (version_id, trip_id, service_date, stop_sequence)
      WHERE d.service_date BETWEEN '2026-11-25' AND '2026-12-22'
      ORDER BY d.service_date, d.version_id, d.trip_id, d.stop_sequence) TO 'labels.csv' CSV HEADER"

GRT predictions (``stop_arrival_facts`` rows with a prediction, kept only when the snapshot falls
in ``[scheduled - (lead + staleness), scheduled - lead]``, here 900 s and 600 s for the frozen
600 s lead and 300 s staleness; any other row is either unavailable at the cutoff or too stale,
so the harness would never use it)::

    PGTZ=UTC psql "$BACKUP_DSN" -c "\copy (SELECT f.version_id, f.trip_id, f.service_date,
      f.stop_sequence, f.header_timestamp, f.predicted_at, f.delay_seconds
      FROM stop_arrival_facts f JOIN stop_times st USING (version_id, trip_id, stop_sequence)
      WHERE f.delay_seconds IS NOT NULL
        AND f.service_date BETWEEN '2026-11-25' AND '2026-12-22'
        AND f.header_timestamp >= gtfs_time(f.service_date,
              coalesce(st.arrival_seconds, st.departure_seconds)) - interval '900 seconds'
        AND f.header_timestamp <= gtfs_time(f.service_date,
              coalesce(st.arrival_seconds, st.departure_seconds)) - interval '600 seconds'
      ORDER BY f.service_date, f.version_id, f.trip_id, f.stop_sequence, f.header_timestamp)
      TO 'grt.csv' CSV HEADER"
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
