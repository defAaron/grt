"""Turn GTFS-rt snapshots into delay facts and realized arrivals in TimescaleDB.

Each snapshot is written in one transaction and every statement is an upsert, so
replaying a snapshot (a Redis redelivery or a second archive pass) changes nothing.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

from google.transit.gtfs_realtime_pb2 import FeedMessage, TripUpdate, VehiclePosition

# static stop_sequence = realtime sequence + offset (measured in spike s2-4, docs/stages.md).
# ION realtime counts stops from 1 while its schedule counts from 0. Bus VehiclePosition
# reports the next stop's sequence even while STOPPED_AT the current one.
TU_SEQ_OFFSET = {"bus_tu": 0, "ion_tu": -1}
STOPPED_SEQ_OFFSET = {"bus_vp": -1, "ion_vp": -1}
STATIC_FEED = {"bus_tu": "bus_static", "ion_tu": "ion_static", "bus_vp": "bus_static", "ion_vp": "ion_static"}
STABLE_SECONDS = 30
NO_PREDICTION = {
    TripUpdate.StopTimeUpdate.SKIPPED,
    TripUpdate.StopTimeUpdate.NO_DATA,
}

STAGING = """
CREATE TEMP TABLE IF NOT EXISTS stage_tu (
    entity_id text, trip_id text, route_id text, vehicle_id text, start_date date, stop_updates jsonb
) ON COMMIT DELETE ROWS;
CREATE TEMP TABLE IF NOT EXISTS stage_stops (
    entity_id text, trip_id text, service_date date, rt_seq integer, stop_id text, predicted bigint
) ON COMMIT DELETE ROWS;
CREATE TEMP TABLE IF NOT EXISTS stage_vp (
    entity_id text, trip_id text, vehicle_id text, route_id text, stop_id text, stop_sequence integer,
    current_status text, latitude double precision, longitude double precision, start_date date
) ON COMMIT DELETE ROWS;
CREATE TEMP TABLE IF NOT EXISTS stage_stopped (
    trip_id text, service_date date, rt_seq integer, stop_id text, observed bigint
) ON COMMIT DELETE ROWS;
"""

# The schedule in effect: the mode's most recently observed version seen at or before the
# snapshot whose service window covers the service date, active for the trip that day.
VERSION_JOIN = """
CROSS JOIN LATERAL (
    SELECT v.version_id FROM static_versions v
    WHERE v.feed_type = %(static)s AND v.first_seen <= %(header)s
      AND s.service_date BETWEEN v.service_start AND v.service_end
    ORDER BY v.first_seen DESC LIMIT 1
) v
JOIN trips t ON t.version_id = v.version_id AND t.trip_id = s.trip_id
JOIN service_days d ON d.version_id = v.version_id AND d.service_id = t.service_id
                   AND d.service_date = s.service_date
JOIN stop_times st ON st.version_id = v.version_id AND st.trip_id = s.trip_id
                  AND st.stop_sequence = s.rt_seq + %(offset)s
                  AND (s.stop_id IS NULL OR st.stop_id = s.stop_id)
"""

UPSERT_TU = """
INSERT INTO trip_updates AS r (feed_type, header_timestamp, entity_id, trip_id, route_id, vehicle_id,
                               start_date, stop_updates)
SELECT %(feed)s, %(header)s, entity_id, trip_id, route_id, vehicle_id, start_date, stop_updates FROM stage_tu
ON CONFLICT (feed_type, header_timestamp, entity_id) DO UPDATE SET
    trip_id = excluded.trip_id, route_id = excluded.route_id, vehicle_id = excluded.vehicle_id,
    start_date = excluded.start_date, stop_updates = excluded.stop_updates
WHERE (r.trip_id, r.route_id, r.vehicle_id, r.start_date, r.stop_updates)
      IS DISTINCT FROM (excluded.trip_id, excluded.route_id, excluded.vehicle_id, excluded.start_date,
                        excluded.stop_updates)
"""

# A trip-update or position more than this far from the scheduled time belongs to another service
# day. On 30 Nov the bus feed sent start_date = the next day for 22 trips still running that
# evening; the trips also ran that next day, so the join succeeded with delays of about -86,400 s.
# Such stops are left unresolved, as for any observation that does not match the schedule.
MAX_OFFSET_SECONDS = 12 * 3600

UPSERT_FACTS = f"""
INSERT INTO stop_arrival_facts AS r (feed_type, header_timestamp, entity_id, version_id, trip_id,
                                     stop_sequence, service_date, scheduled_at, predicted_at, delay_seconds)
SELECT %(feed)s, %(header)s, s.entity_id, v.version_id, s.trip_id, st.stop_sequence, s.service_date,
       sched.at, to_timestamp(s.predicted),
       (s.predicted - extract(epoch FROM sched.at))::integer
FROM stage_stops s
{VERSION_JOIN}
CROSS JOIN LATERAL (
    SELECT gtfs_time(s.service_date, coalesce(st.arrival_seconds, st.departure_seconds)) AS at
) sched
WHERE sched.at IS NOT NULL
  AND abs(coalesce(s.predicted, extract(epoch FROM %(header)s)) - extract(epoch FROM sched.at))
      < {MAX_OFFSET_SECONDS}
ON CONFLICT (feed_type, header_timestamp, entity_id, stop_sequence) DO UPDATE SET
    version_id = excluded.version_id, trip_id = excluded.trip_id, service_date = excluded.service_date,
    scheduled_at = excluded.scheduled_at, predicted_at = excluded.predicted_at,
    delay_seconds = excluded.delay_seconds
WHERE (r.version_id, r.trip_id, r.service_date, r.scheduled_at, r.predicted_at, r.delay_seconds)
      IS DISTINCT FROM (excluded.version_id, excluded.trip_id, excluded.service_date,
                        excluded.scheduled_at, excluded.predicted_at, excluded.delay_seconds)
"""

# Fallback rule: a stop that was in the trip's previous snapshot but now sits before the first
# predicted stop has dropped off. If its last two predictions agree within STABLE_SECONDS,
# the last one is the realized arrival. STOPPED_AT evidence, when present, wins.
STABLE_DROPOFF = """
WITH cur AS (
    SELECT version_id, trip_id, service_date, min(stop_sequence) AS low
    FROM stop_arrival_facts
    WHERE feed_type = %(feed)s AND header_timestamp = %(header)s AND predicted_at IS NOT NULL
    GROUP BY 1, 2, 3
), prev AS (
    SELECT c.*, p.header_timestamp AS prev_header FROM cur c
    CROSS JOIN LATERAL (
        SELECT f.header_timestamp FROM stop_arrival_facts f
        WHERE f.feed_type = %(feed)s AND f.version_id = c.version_id AND f.trip_id = c.trip_id
          AND f.service_date = c.service_date AND f.header_timestamp < %(header)s
          AND f.header_timestamp >= %(header)s - interval '6 hours' AND f.predicted_at IS NOT NULL
        ORDER BY f.header_timestamp DESC LIMIT 1
    ) p
), gone AS (
    SELECT DISTINCT f.version_id, f.trip_id, f.service_date, f.stop_sequence
    FROM prev p JOIN stop_arrival_facts f
      ON f.feed_type = %(feed)s AND f.header_timestamp = p.prev_header AND f.version_id = p.version_id
     AND f.trip_id = p.trip_id AND f.service_date = p.service_date AND f.stop_sequence < p.low
     AND f.predicted_at IS NOT NULL
     -- Implied by prev_header, but only constant bounds let the planner skip old chunks. Without
     -- them it can hash-join against a scan of every stored fact, on every snapshot.
     AND f.header_timestamp < %(header)s
     AND f.header_timestamp >= %(header)s - interval '6 hours'
), last2 AS (
    SELECT g.*, l.predicted_at, l.rn FROM gone g
    CROSS JOIN LATERAL (
        SELECT x.predicted_at, row_number() OVER (ORDER BY x.header_timestamp DESC) AS rn
        FROM (
            SELECT f.predicted_at, f.header_timestamp FROM stop_arrival_facts f
            WHERE f.feed_type = %(feed)s AND f.version_id = g.version_id AND f.trip_id = g.trip_id
              AND f.service_date = g.service_date AND f.stop_sequence = g.stop_sequence
              AND f.header_timestamp < %(header)s AND f.predicted_at IS NOT NULL
            ORDER BY f.header_timestamp DESC LIMIT 2
        ) x
    ) l
)
INSERT INTO realized_arrivals (version_id, trip_id, service_date, stop_sequence, realized_at, source,
                               observed_at)
SELECT a.version_id, a.trip_id, a.service_date, a.stop_sequence, a.predicted_at, 'stable_dropoff',
       %(header)s
FROM last2 a JOIN last2 b
  ON (b.version_id, b.trip_id, b.service_date, b.stop_sequence, b.rn)
   = (a.version_id, a.trip_id, a.service_date, a.stop_sequence, 2)
WHERE a.rn = 1 AND abs(extract(epoch FROM a.predicted_at - b.predicted_at)) <= %(stable)s
ON CONFLICT DO NOTHING
"""

UPSERT_VP = """
INSERT INTO vehicle_positions AS r (feed_type, header_timestamp, entity_id, trip_id, vehicle_id, route_id,
                                    stop_id, stop_sequence, current_status, latitude, longitude, start_date)
SELECT %(feed)s, %(header)s, s.* FROM stage_vp s
ON CONFLICT (feed_type, header_timestamp, entity_id) DO UPDATE SET
    trip_id = excluded.trip_id, vehicle_id = excluded.vehicle_id, route_id = excluded.route_id,
    stop_id = excluded.stop_id, stop_sequence = excluded.stop_sequence,
    current_status = excluded.current_status, latitude = excluded.latitude,
    longitude = excluded.longitude, start_date = excluded.start_date
WHERE (r.trip_id, r.vehicle_id, r.route_id, r.stop_id, r.stop_sequence, r.current_status, r.latitude,
       r.longitude, r.start_date)
      IS DISTINCT FROM (excluded.trip_id, excluded.vehicle_id, excluded.route_id, excluded.stop_id,
                        excluded.stop_sequence, excluded.current_status, excluded.latitude,
                        excluded.longitude, excluded.start_date)
"""

# Primary rule: the earliest STOPPED_AT observation of the stop. Order independent.
STOPPED_AT = f"""
INSERT INTO realized_arrivals AS r (version_id, trip_id, service_date, stop_sequence, realized_at, source,
                                    observed_at)
SELECT DISTINCT ON (v.version_id, s.trip_id, s.service_date, st.stop_sequence)
       v.version_id, s.trip_id, s.service_date, st.stop_sequence, to_timestamp(s.observed), 'stopped_at',
       %(header)s
FROM stage_stopped s
{VERSION_JOIN}
WHERE abs(s.observed - extract(epoch FROM gtfs_time(s.service_date,
                                                    coalesce(st.arrival_seconds, st.departure_seconds))))
      < {MAX_OFFSET_SECONDS}
ORDER BY v.version_id, s.trip_id, s.service_date, st.stop_sequence, s.observed
ON CONFLICT (version_id, trip_id, service_date, stop_sequence) DO UPDATE SET
    realized_at = excluded.realized_at, source = excluded.source, observed_at = excluded.observed_at
WHERE r.source <> 'stopped_at' OR excluded.realized_at < r.realized_at
"""


def service_date(value: str) -> date | None:
    if len(value) == 8 and value.isdigit():
        return date(int(value[:4]), int(value[4:6]), int(value[6:]))
    return None


def _tu_rows(msg: FeedMessage):
    raw, stops = {}, {}
    for e in msg.entity:
        if not e.HasField("trip_update"):
            continue
        tu = e.trip_update
        trip = tu.trip
        day = service_date(trip.start_date)
        updates = []
        for stu in tu.stop_time_update:
            event = stu.arrival if stu.HasField("arrival") else stu.departure
            predicted = event.time if event.HasField("time") else None
            if stu.schedule_relationship in NO_PREDICTION:
                predicted = None
            seq = stu.stop_sequence if stu.HasField("stop_sequence") else None
            updates.append(
                {
                    "stop_sequence": seq,
                    "stop_id": stu.stop_id or None,
                    "arrival": stu.arrival.time if stu.arrival.HasField("time") else None,
                    "departure": stu.departure.time if stu.departure.HasField("time") else None,
                    "schedule_relationship": TripUpdate.StopTimeUpdate.ScheduleRelationship.Name(
                        stu.schedule_relationship
                    ),
                }
            )
            if day and trip.trip_id and seq is not None:
                stops.setdefault((e.id, seq), (e.id, trip.trip_id, day, seq, stu.stop_id or None, predicted))
        raw[e.id] = (
            e.id,
            trip.trip_id or None,
            trip.route_id or None,
            tu.vehicle.id or None,
            day,
            json.dumps(updates),
        )
    return list(raw.values()), list(stops.values())


def _vp_rows(msg: FeedMessage):
    raw, stopped = {}, []
    for e in msg.entity:
        if not e.HasField("vehicle"):
            continue
        vp = e.vehicle
        trip = vp.trip
        day = service_date(trip.start_date)
        seq = vp.current_stop_sequence if vp.HasField("current_stop_sequence") else None
        status = (
            VehiclePosition.VehicleStopStatus.Name(vp.current_status)
            if vp.HasField("current_status")
            else None
        )
        position = vp.position if vp.HasField("position") else None
        raw[e.id] = (
            e.id,
            trip.trip_id or None,
            vp.vehicle.id or None,
            trip.route_id or None,
            vp.stop_id or None,
            seq,
            status,
            position.latitude if position else None,
            position.longitude if position else None,
            day,
        )
        if status == "STOPPED_AT" and day and trip.trip_id and seq is not None:
            stopped.append((trip.trip_id, day, seq, vp.stop_id or None, vp.timestamp or msg.header.timestamp))
    return list(raw.values()), stopped


def _copy(cur, table, rows):
    with cur.copy(f"COPY {table} FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


PREDICTIONS = """
SELECT count(*) FROM stop_arrival_facts
WHERE feed_type = %(feed)s AND header_timestamp = %(header)s AND predicted_at IS NOT NULL
"""


def process_snapshot(conn, feed: str, msg: FeedMessage) -> int | None:
    """Upsert one realtime snapshot. Safe to repeat.

    For trip updates, returns the number of stop_arrival_facts rows with a prediction stored for
    this snapshot (the "arrival predictions" counted by quality.ingest_latency); None for positions.
    """
    if feed not in STATIC_FEED:
        raise ValueError(f"processor does not handle {feed}")
    if not msg.header.HasField("timestamp"):
        raise ValueError("snapshot has no header timestamp")
    params = {
        "feed": feed,
        "header": datetime.fromtimestamp(msg.header.timestamp, UTC),
        "static": STATIC_FEED[feed],
        "stable": STABLE_SECONDS,
    }
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(STAGING)
        if feed.endswith("_tu"):
            raw, stops = _tu_rows(msg)
            _copy(cur, "stage_tu", raw)
            _copy(cur, "stage_stops", stops)
            params["offset"] = TU_SEQ_OFFSET[feed]
            cur.execute(UPSERT_TU, params)
            cur.execute(UPSERT_FACTS, params)
            cur.execute(STABLE_DROPOFF, params)
            cur.execute(PREDICTIONS, params)
            predictions = cur.fetchone()[0]
        else:
            raw, stopped = _vp_rows(msg)
            _copy(cur, "stage_vp", raw)
            _copy(cur, "stage_stopped", stopped)
            params["offset"] = STOPPED_SEQ_OFFSET[feed]
            cur.execute(UPSERT_VP, params)
            cur.execute(STOPPED_AT, params)
            predictions = None
    return predictions
