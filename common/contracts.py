"""Version 1 Redis Streams records. Each realtime entry is a full feed snapshot."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import ClassVar

from google.protobuf.json_format import MessageToJson, Parse
from google.transit.gtfs_realtime_pb2 import FeedMessage


@dataclass
class Snapshot:
    feed: str
    fetch_unix_ms: int
    payload: FeedMessage
    schema_version: ClassVar[int] = 1

    def fields(self) -> dict[str, str]:
        return {
            "schema_version": str(self.schema_version),
            "feed": self.feed,
            "fetch_unix_ms": str(self.fetch_unix_ms),
            "payload": MessageToJson(self.payload, preserving_proto_field_name=True, indent=None),
        }


class VehiclePositions(Snapshot):
    pass


class TripUpdates(Snapshot):
    pass


class Alerts(Snapshot):
    pass


@dataclass
class StaticVersion:
    feed: str
    fetch_unix_ms: int
    sha256: str
    archive_path: str
    service_start: str
    service_end: str
    schema_version: ClassVar[int] = 1

    def fields(self) -> dict[str, str]:
        values = asdict(self)
        for key in ("feed", "fetch_unix_ms"):
            del values[key]
        return {
            "schema_version": str(self.schema_version),
            "feed": self.feed,
            "fetch_unix_ms": str(self.fetch_unix_ms),
            "payload": json.dumps(values),
        }


STREAMS = {
    "bus_vp": ("grt.vp", VehiclePositions),
    "ion_vp": ("grt.vp", VehiclePositions),
    "bus_tu": ("grt.tu", TripUpdates),
    "ion_tu": ("grt.tu", TripUpdates),
    "alerts": ("grt.alerts", Alerts),
    "bus_static": ("grt.static", StaticVersion),
    "ion_static": ("grt.static", StaticVersion),
}


def deserialize(stream: str, fields: dict[str, str]) -> Snapshot | StaticVersion:
    feed = fields["feed"]
    if fields["schema_version"] != "1" or feed not in STREAMS or STREAMS[feed][0] != stream:
        raise ValueError("unsupported stream, feed or schema version")
    model = STREAMS[feed][1]
    timestamp = int(fields["fetch_unix_ms"])
    if model is StaticVersion:
        return StaticVersion(feed, timestamp, **json.loads(fields["payload"]))
    return model(feed, timestamp, Parse(fields["payload"], FeedMessage()))
