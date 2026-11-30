-- Stage 2 acceptance: yesterday's realized delays at University of Waterloo Station
-- (bus platforms and both ION platforms). "Yesterday" is the previous calendar day in
-- America/Toronto, by scheduled arrival time. delay_seconds = realized - scheduled.
--   docker compose exec -T timescale sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
--     < quality/sql/uw_station_yesterday.sql
WITH bounds AS (
    SELECT (date_trunc('day', now() AT TIME ZONE 'America/Toronto') - interval '1 day')
               AT TIME ZONE 'America/Toronto' AS lo,
           date_trunc('day', now() AT TIME ZONE 'America/Toronto') AT TIME ZONE 'America/Toronto' AS hi
)
SELECT a.stop_name, a.stop_id, a.route_id, a.trip_id,
       a.scheduled_at AT TIME ZONE 'America/Toronto' AS scheduled_local,
       a.realized_at AT TIME ZONE 'America/Toronto' AS realized_local,
       a.delay_seconds, a.source
FROM arrival_delays a, bounds b
WHERE a.stop_name ILIKE 'University Of Waterloo Station%'
  AND a.scheduled_at >= b.lo AND a.scheduled_at < b.hi
ORDER BY a.scheduled_at, a.stop_id;
