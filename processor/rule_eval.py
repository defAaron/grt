"""Measure the realized-arrival rule on archived days (promoted from spike s2-4).

    uv run python -m processor.rule_eval ~/grt-archive 2026-11-26 --mode bus

Reads <archive>/rt/<mode>_{tu,vp}/<DAY>/*.pb.gz in fetch order and prints JSON comparing
first STOPPED_AT with the trip-update predictions and the time each stop drops off.
Keys are (start_date, trip_id, static stop_sequence). This is a file-only reimplementation
of the rule, independent of the SQL in processor/process.py, so tests use it as an oracle.
"""

import argparse
import gzip
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from google.transit.gtfs_realtime_pb2 import VehiclePosition

from ingest.parse import parse_feed
from processor.process import NO_PREDICTION, STABLE_SECONDS, STOPPED_SEQ_OFFSET, TU_SEQ_OFFSET

TU_OFFSET = {mode: TU_SEQ_OFFSET[f"{mode}_tu"] for mode in ("bus", "ion")}
VP_STOPPED_OFFSET = {mode: STOPPED_SEQ_OFFSET[f"{mode}_vp"] for mode in ("bus", "ion")}


def feeds(archive, feed, days, corrupt):
    for day in days:
        for path in sorted((archive / "rt" / feed / day).glob("*.pb.gz")):
            try:
                yield parse_feed(gzip.decompress(path.read_bytes()))
            except Exception:  # noqa: BLE001 - count and skip unreadable snapshots
                corrupt.append(str(path))


def first_stopped(archive, mode, days, corrupt):
    first = {}
    for msg in feeds(archive, f"{mode}_vp", days, corrupt):
        for e in msg.entity:
            vp = e.vehicle
            if (
                vp.current_status == VehiclePosition.STOPPED_AT
                and vp.HasField("current_status")
                and vp.trip.trip_id
                and vp.HasField("current_stop_sequence")
            ):
                seq = vp.current_stop_sequence + VP_STOPPED_OFFSET[mode]
                first.setdefault(
                    (vp.trip.start_date, vp.trip.trip_id, seq), vp.timestamp or msg.header.timestamp
                )
    return first


def predictions(archive, mode, days, corrupt):
    """Prediction history per stop and the header time at which each stop dropped off."""
    history = defaultdict(list)
    dropped = {}
    for msg in feeds(archive, f"{mode}_tu", days, corrupt):
        ts = msg.header.timestamp
        for e in msg.entity:
            tu = e.trip_update
            trip = (tu.trip.start_date, tu.trip.trip_id)
            present = []
            for stu in tu.stop_time_update:
                event = stu.arrival if stu.HasField("arrival") else stu.departure
                served = stu.schedule_relationship not in NO_PREDICTION
                if stu.HasField("stop_sequence") and event.time and served:
                    seq = stu.stop_sequence + TU_OFFSET[mode]
                    present.append(seq)
                    history[(*trip, seq)].append((ts, event.time))
            if present:
                for seq in range(min(present)):
                    key = (*trip, seq)
                    if key in history and key not in dropped:
                        dropped[key] = ts
    return history, dropped


def summary(values):
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    absolute = [abs(v) for v in values]
    return {
        "n": len(values),
        "median_s": statistics.median(values),
        "p10_s": ordered[len(ordered) // 10],
        "p90_s": ordered[len(ordered) * 9 // 10],
        "within_30s": round(sum(a <= 30 for a in absolute) / len(values), 3),
        "within_60s": round(sum(a <= 60 for a in absolute) / len(values), 3),
    }


def stable(points, tolerance=STABLE_SECONDS):
    """The last two predictions before drop-off agree within `tolerance` seconds."""
    return len(points) >= 2 and abs(points[-1][1] - points[-2][1]) <= tolerance


def expected_realized(archive, mode, days):
    """{key: (unix_seconds, source)} under the rule: first STOPPED_AT, else stable drop-off."""
    corrupt = []
    stopped = first_stopped(archive, mode, days, corrupt)
    history, dropped = predictions(archive, mode, days, corrupt)
    out = {k: (history[k][-1][1], "stable_dropoff") for k in dropped if stable(history[k])}
    out.update({k: (t, "stopped_at") for k, t in stopped.items()})
    return out


def analyze(archive, mode, days):
    corrupt = []
    stopped = first_stopped(archive, mode, days, corrupt)
    history, dropped = predictions(archive, mode, days, corrupt)
    both = [k for k in dropped if k in stopped]
    is_stable = {k: stable(history[k]) for k in dropped}
    out = {
        "mode": mode,
        "days": days,
        "corrupt_files": len(corrupt),
        "tu_stop_instances": len(history),
        "dropped_while_trip_present": len(dropped),
        "first_stopped_at": len(stopped),
        "dropped_with_stopped_at": len(both),
        "stopped_at_coverage_of_dropped": round(len(both) / len(dropped), 3),
        "stable_share_of_dropped": round(sum(is_stable.values()) / len(dropped), 3),
        "last_prediction_not_after_dropoff": round(
            sum(history[k][-1][1] <= dropped[k] for k in dropped) / len(dropped), 3
        ),
        # Fallback error measured on stops where STOPPED_AT is also known.
        "fallback_minus_stopped_all": summary([history[k][-1][1] - stopped[k] for k in both]),
        "fallback_minus_stopped_stable": summary(
            [history[k][-1][1] - stopped[k] for k in both if is_stable[k]]
        ),
        "fallback_minus_stopped_unstable": summary(
            [history[k][-1][1] - stopped[k] for k in both if not is_stable[k]]
        ),
        "dropoff_header_minus_stopped": summary([dropped[k] - stopped[k] for k in both]),
    }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("days", nargs="+")
    parser.add_argument("--mode", choices=("bus", "ion"), default="bus")
    args = parser.parse_args()
    json.dump(analyze(args.archive, args.mode, args.days), sys.stdout, indent=2)
    print()
