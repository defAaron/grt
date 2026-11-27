"""Summaries of raw GTFS-rt and GTFS static payloads.

Used by the fetch CLI (Stage 1) to print entity counts, and reusable by the poller
(Stage 2). These functions only read bytes; they never touch the archive.
"""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from typing import Any

from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2

from common.contracts import STREAMS, StaticVersion


def parse_feed(raw: bytes) -> gtfs_realtime_pb2.FeedMessage:
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.ParseFromString(raw)
    return msg


def summarize_rt(raw: bytes, now_unix: float | None = None) -> dict[str, Any]:
    """Entity counts and header facts for one GTFS-rt snapshot.

    Raises DecodeError if the bytes are not a valid FeedMessage.
    """
    msg = parse_feed(raw)
    vehicles = with_position = trip_updates = stus = stus_with_delay = alerts = 0
    route_ids: set[str] = set()
    for e in msg.entity:
        if e.HasField("vehicle"):
            vehicles += 1
            if e.vehicle.HasField("position"):
                with_position += 1
            if e.vehicle.trip.route_id:
                route_ids.add(e.vehicle.trip.route_id)
        if e.HasField("trip_update"):
            trip_updates += 1
            tu = e.trip_update
            if tu.trip.route_id:
                route_ids.add(tu.trip.route_id)
            for stu in tu.stop_time_update:
                stus += 1
                arr, dep = stu.arrival, stu.departure
                if (stu.HasField("arrival") and arr.HasField("delay")) or (
                    stu.HasField("departure") and dep.HasField("delay")
                ):
                    stus_with_delay += 1
        if e.HasField("alert"):
            alerts += 1
    header_ts = msg.header.timestamp or None
    return {
        "gtfs_realtime_version": msg.header.gtfs_realtime_version,
        "incrementality": gtfs_realtime_pb2.FeedHeader.Incrementality.Name(msg.header.incrementality),
        "header_timestamp": header_ts,
        "header_age_s": round(now_unix - header_ts, 1) if (now_unix is not None and header_ts) else None,
        "entities": len(msg.entity),
        "vehicles": vehicles,
        "vehicles_with_position": with_position,
        "trip_updates": trip_updates,
        "stop_time_updates": stus,
        "stop_time_updates_with_delay": stus_with_delay,
        "alerts": alerts,
        "route_ids": len(route_ids),
    }


def _rows(zf: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    with zf.open(name) as fh:
        return list(csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")))


def _count_rows(zf: zipfile.ZipFile, name: str) -> int:
    with zf.open(name) as fh:
        return max(0, sum(1 for _ in fh) - 1)  # minus header line


def summarize_static(raw: bytes) -> dict[str, Any]:
    """Row counts and service-date window for one GTFS static zip.

    The service window is the min/max over calendar.txt (start/end_date) and
    calendar_dates.txt (date, exception_type 1 only). The bus feed currently ships
    calendar_dates only, and its max date drives the static-expiry alert.
    """
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = set(zf.namelist())
        out: dict[str, Any] = {"files": sorted(names)}
        for f in ("routes.txt", "stops.txt", "trips.txt", "stop_times.txt"):
            out[f.removesuffix(".txt")] = _count_rows(zf, f) if f in names else None
        dates: list[str] = []
        if "calendar.txt" in names:
            for r in _rows(zf, "calendar.txt"):
                dates += [r["start_date"], r["end_date"]]
        if "calendar_dates.txt" in names:
            dates += [r["date"] for r in _rows(zf, "calendar_dates.txt") if r.get("exception_type") == "1"]
        dates = [d for d in dates if d]
        out["service_start"] = min(dates) if dates else None
        out["service_end"] = max(dates) if dates else None
    return out


__all__ = ["DecodeError", "parse_feed", "summarize_rt", "summarize_static"]


def stream_record(feed: str, fetch_unix_ms: int, raw: bytes, archive_path: str):
    """Map archived bytes to the corresponding stream's versioned record."""
    stream, model = STREAMS[feed]
    if model is StaticVersion:
        summary = summarize_static(raw)
        if not summary["service_start"] or not summary["service_end"]:
            raise ValueError("static feed has no service window")
        record = StaticVersion(
            feed,
            fetch_unix_ms,
            hashlib.sha256(raw).hexdigest(),
            archive_path,
            summary["service_start"],
            summary["service_end"],
        )
    else:
        payload = parse_feed(raw)
        if not payload.IsInitialized() or not payload.header.HasField("timestamp"):
            raise ValueError("incomplete GTFS-rt snapshot or missing header timestamp")
        record = model(feed, fetch_unix_ms, payload)
    return stream, record
