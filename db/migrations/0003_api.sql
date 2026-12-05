-- Indexes for the Stage 4 API. /stop/{id} finds a stop's scheduled visits by stop_id and its
-- recent realized arrivals by time; neither lookup has an index in 0001/0002.
-- For an existing database apply once, as for 0002.
BEGIN;
CREATE INDEX IF NOT EXISTS stop_times_stop_idx ON stop_times (version_id, stop_id);
CREATE INDEX IF NOT EXISTS realized_arrivals_realized_at_idx ON realized_arrivals (realized_at DESC);
COMMIT;
