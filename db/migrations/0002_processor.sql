BEGIN;

-- GTFS time origin: noon minus 12 h on the service date in America/Toronto, so
-- values above 86400 and DST-change days resolve correctly.
CREATE FUNCTION gtfs_time(service_date date, seconds integer) RETURNS timestamptz
LANGUAGE sql STABLE STRICT AS $$
    SELECT ((service_date + time '12:00') AT TIME ZONE 'America/Toronto')
           - interval '12 hours' + seconds * interval '1 second'
$$;

ALTER TABLE vehicle_positions ADD COLUMN start_date date;

-- Realized times live once per stop in realized_arrivals, not on every snapshot.
ALTER TABLE stop_arrival_facts DROP COLUMN realized_at;
-- predicted_at - scheduled_at in seconds; NULL when there is no prediction.
ALTER TABLE stop_arrival_facts ADD COLUMN delay_seconds integer;
CREATE INDEX stop_arrival_facts_trip_idx ON stop_arrival_facts
    (feed_type, version_id, trip_id, service_date, header_timestamp DESC, stop_sequence);
CREATE INDEX stop_arrival_facts_stop_idx ON stop_arrival_facts
    (feed_type, version_id, trip_id, service_date, stop_sequence, header_timestamp DESC);

-- One realized arrival per scheduled stop visit (docs/stages.md, realized-arrival rule).
CREATE TABLE realized_arrivals (
    version_id bigint NOT NULL, trip_id text NOT NULL, service_date date NOT NULL,
    stop_sequence integer NOT NULL,
    realized_at timestamptz NOT NULL,
    source text NOT NULL CHECK (source IN ('stopped_at', 'stable_dropoff')),
    observed_at timestamptz NOT NULL,
    PRIMARY KEY (version_id, trip_id, service_date, stop_sequence),
    FOREIGN KEY (version_id, trip_id, stop_sequence) REFERENCES stop_times
);

CREATE VIEW arrival_delays AS
SELECT r.service_date, t.route_id, r.trip_id, r.stop_sequence, st.stop_id, s.stop_name,
       gtfs_time(r.service_date, coalesce(st.arrival_seconds, st.departure_seconds)) AS scheduled_at,
       r.realized_at, r.source,
       extract(epoch FROM r.realized_at
               - gtfs_time(r.service_date, coalesce(st.arrival_seconds, st.departure_seconds)))::integer
           AS delay_seconds,
       r.version_id
FROM realized_arrivals r
JOIN stop_times st USING (version_id, trip_id, stop_sequence)
JOIN trips t USING (version_id, trip_id)
JOIN stops s ON s.version_id = st.version_id AND s.stop_id = st.stop_id;

COMMIT;
