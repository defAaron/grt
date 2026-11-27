BEGIN;
CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE static_versions (
    version_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    feed_type text NOT NULL CHECK (feed_type IN ('bus_static','ion_static')),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    first_seen timestamptz NOT NULL,
    service_start date NOT NULL,
    service_end date NOT NULL CHECK (service_end >= service_start),
    UNIQUE (feed_type, sha256)
);

CREATE TABLE routes (
    version_id bigint REFERENCES static_versions,
    route_id text, short_name text, long_name text, route_type integer NOT NULL,
    PRIMARY KEY (version_id, route_id)
);
CREATE TABLE stops (
    version_id bigint REFERENCES static_versions,
    stop_id text, stop_name text, latitude double precision, longitude double precision,
    PRIMARY KEY (version_id, stop_id)
);
-- Expand calendar.txt and apply calendar_dates exceptions during static import.
CREATE TABLE service_days (
    version_id bigint REFERENCES static_versions,
    service_id text, service_date date,
    PRIMARY KEY (version_id, service_id, service_date)
);
CREATE TABLE trips (
    version_id bigint, trip_id text, route_id text NOT NULL, service_id text NOT NULL,
    PRIMARY KEY (version_id, trip_id),
    FOREIGN KEY (version_id, route_id) REFERENCES routes
);
CREATE TABLE stop_times (
    version_id bigint, trip_id text, stop_sequence integer, stop_id text NOT NULL,
    arrival_seconds integer, departure_seconds integer,
    PRIMARY KEY (version_id, trip_id, stop_sequence),
    FOREIGN KEY (version_id, trip_id) REFERENCES trips,
    FOREIGN KEY (version_id, stop_id) REFERENCES stops
);

CREATE TABLE vehicle_positions (
    feed_type text CHECK (feed_type IN ('bus_vp','ion_vp')),
    header_timestamp timestamptz, entity_id text,
    trip_id text, vehicle_id text, route_id text, stop_id text, stop_sequence integer,
    current_status text, latitude double precision, longitude double precision,
    PRIMARY KEY (feed_type, header_timestamp, entity_id)
);
SELECT create_hypertable('vehicle_positions', 'header_timestamp');

CREATE TABLE trip_updates (
    feed_type text CHECK (feed_type IN ('bus_tu','ion_tu')),
    header_timestamp timestamptz, entity_id text,
    trip_id text, route_id text, vehicle_id text, start_date date, stop_updates jsonb NOT NULL,
    PRIMARY KEY (feed_type, header_timestamp, entity_id)
);
SELECT create_hypertable('trip_updates', 'header_timestamp');

CREATE TABLE stop_arrival_facts (
    feed_type text CHECK (feed_type IN ('bus_tu','ion_tu')),
    header_timestamp timestamptz, entity_id text,
    version_id bigint NOT NULL, trip_id text NOT NULL, stop_sequence integer, service_date date NOT NULL,
    scheduled_at timestamptz NOT NULL, predicted_at timestamptz, realized_at timestamptz,
    PRIMARY KEY (feed_type, header_timestamp, entity_id, stop_sequence),
    FOREIGN KEY (version_id, trip_id, stop_sequence) REFERENCES stop_times
);
SELECT create_hypertable('stop_arrival_facts', 'header_timestamp');
COMMIT;
