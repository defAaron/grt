-- Per-snapshot ingest timings for the live Redis path (docs/contracts.md, "Ingest latency").
-- Additive and idempotent: it only creates a new table, never alters or drops existing data, and
-- re-running it is a no-op. For an existing database apply once, as for 0002:
--   psql -v ON_ERROR_STOP=1 -f db/migrations/0005_ingest_timings.sql
-- Until it is applied the processor keeps ingesting and logs once that timings are off.
BEGIN;
CREATE TABLE IF NOT EXISTS ingest_timings (
    feed_type text NOT NULL CHECK (feed_type IN ('bus_tu','ion_tu','bus_vp','ion_vp')),
    -- Recorder clock: fetch_unix_ms, taken just before the HTTP request (the archive file name).
    fetched_at timestamptz NOT NULL,
    -- GRT's clock: the snapshot's header.timestamp.
    header_timestamp timestamptz NOT NULL,
    -- Redis server clock: the millisecond part of the stream entry ID assigned at XADD.
    published_at timestamptz,
    -- Processor clock: when the processor started on the entry, and when COMMIT returned.
    started_at timestamptz NOT NULL,
    committed_at timestamptz NOT NULL,
    -- Monotonic clock on the processor: started_at to committed_at, immune to wall-clock steps.
    process_ms double precision NOT NULL,
    -- Trip updates only: stop_arrival_facts rows with a prediction written for this snapshot.
    predictions integer,
    -- The first commit wins; a redelivered entry does not overwrite it.
    PRIMARY KEY (feed_type, fetched_at)
);
SELECT create_hypertable('ingest_timings', 'fetched_at',
                         chunk_time_interval => INTERVAL '7 days', if_not_exists => true);
COMMIT;
