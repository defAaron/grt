"""Small GTFS-realtime snapshot builders for unit tests."""

from google.transit.gtfs_realtime_pb2 import FeedMessage, VehiclePosition


def feed(header: int) -> FeedMessage:
    msg = FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = header
    return msg


def trip_update(header, trip_id, start_date, stops, entity_id=None):
    """stops: [(stop_sequence, stop_id, unix_time or None, schedule_relationship=0)]."""
    msg = feed(header)
    tu = msg.entity.add(id=entity_id or trip_id).trip_update
    tu.trip.trip_id, tu.trip.start_date = trip_id, start_date
    for seq, stop_id, at, *rel in stops:
        stu = tu.stop_time_update.add(stop_sequence=seq, stop_id=stop_id)
        stu.schedule_relationship = rel[0] if rel else 0
        if at is not None:
            stu.arrival.time = at
            stu.departure.time = at
    return msg


def vehicle(
    header, trip_id, start_date, seq, status=VehiclePosition.STOPPED_AT, timestamp=None, entity_id="V1"
):
    msg = feed(header)
    vp = msg.entity.add(id=entity_id).vehicle
    vp.trip.trip_id, vp.trip.start_date = trip_id, start_date
    vp.current_stop_sequence = seq
    vp.current_status = status
    vp.timestamp = timestamp or header
    vp.position.latitude, vp.position.longitude = 43.47, -80.54
    return msg
