"""Report first explicit STOPPED_AT observations per trip instance and stop."""

import argparse
import csv
import gzip
import sys
from pathlib import Path

from google.transit.gtfs_realtime_pb2 import VehiclePosition

from ingest.parse import parse_feed


def observations(paths):
    seen = set()
    for path in sorted(paths):
        msg = parse_feed(gzip.decompress(path.read_bytes()))
        for entity in msg.entity:
            vp = entity.vehicle
            if not (
                vp.HasField("current_status")
                and vp.current_status == VehiclePosition.STOPPED_AT
                and vp.trip.start_date
                and vp.trip.trip_id
                and vp.HasField("current_stop_sequence")
            ):
                continue
            key = (
                vp.trip.start_date,
                vp.trip.start_time,
                vp.trip.trip_id,
                vp.current_stop_sequence,
                vp.stop_id,
            )
            if key not in seen:
                seen.add(key)
                yield (*key, vp.timestamp or msg.header.timestamp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout)
    writer.writerow(("start_date", "start_time", "trip_id", "stop_sequence", "stop_id", "observed_unix"))
    writer.writerows(observations(args.paths))
