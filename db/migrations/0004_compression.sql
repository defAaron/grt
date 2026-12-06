-- Stage 5a: compress hypertable chunks once their data is older than 14 days (docs/stages.md).
-- Compression is lossless; compressed chunks still accept the processor's upserts and backfills
-- (slower, as the affected rows are decompressed first). For an existing database apply once,
-- as for 0002: psql -v ON_ERROR_STOP=1 -f db/migrations/0004_compression.sql
BEGIN;
ALTER TABLE vehicle_positions SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'feed_type',
    timescaledb.compress_orderby = 'header_timestamp DESC, entity_id'
);
ALTER TABLE trip_updates SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'feed_type',
    timescaledb.compress_orderby = 'header_timestamp DESC, entity_id'
);
ALTER TABLE stop_arrival_facts SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'feed_type',
    timescaledb.compress_orderby = 'header_timestamp DESC, entity_id, stop_sequence'
);
SELECT add_compression_policy('vehicle_positions', INTERVAL '14 days', if_not_exists => true);
SELECT add_compression_policy('trip_updates', INTERVAL '14 days', if_not_exists => true);
SELECT add_compression_policy('stop_arrival_facts', INTERVAL '14 days', if_not_exists => true);
COMMIT;
