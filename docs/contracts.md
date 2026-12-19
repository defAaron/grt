# Stage 2 storage and stream contracts

Each XADD carries one immutable snapshot. The four Redis fields are UTF-8 strings. Use `schema_version=1`, the recorder's `feed` name, decimal `fetch_unix_ms` from the filename, and JSON `payload`. The Redis entry ID records publication order. Consumers use the feed header's Unix seconds for observation time.

| Stream | Feed | Payload |
| --- | --- | --- |
| grt.vp | bus_vp, ion_vp | GTFS-realtime FeedMessage with vehicle entities |
| grt.tu | bus_tu, ion_tu | FeedMessage with trip_update entities and ordered stop_time_update lists |
| grt.alerts | alerts | FeedMessage with alert entities, translations and active periods |
| grt.static | bus_static, ion_static | Object containing sha256 of the original ZIP, archive_path relative to the archive root, service_start and service_end as YYYYMMDD strings |

Realtime payloads follow protobuf JSON with original snake_case field names and decimal strings for 64-bit integers. Empty snapshots retain the header. Optional GTFS fields retain presence. Use common.contracts.deserialize on decoded Redis fields to recover the typed protobuf or static record.

## Replay and schedule joins

Insert vehicle positions and trip updates with ON CONFLICT (feed_type, header_timestamp, entity_id) DO UPDATE. Convert header seconds with to_timestamp. For derived stop facts include the matched static stop_sequence in the conflict target. Keep missing predictions NULL. Store scheduled times as seconds from the service day origin, including values above 86400, and resolve the service day in America/Toronto.

Load a static ZIP in one transaction keyed by (feed_type, sha256). Preserve the earliest first_seen on replay. Within each version namespace every GTFS identifier by version_id. Expand the weekly calendar and apply added and removed service dates into service_days. Choose the matching mode's most recently observed version with first_seen at or before the observation and an inclusive window covering the trip service date. Verify service_days for the trip, then join stop_times by version, trip and sequence. Leave unmatched observations unresolved. Persist the selected version on derived facts.

## Processor

Migration `0002_processor.sql` adds `gtfs_time(service_date, seconds)` (noon minus 12 h in America/Toronto), `vehicle_positions.start_date`, `stop_arrival_facts.delay_seconds` (predicted − scheduled, NULL without a prediction), and `realized_arrivals`, one row per scheduled stop visit with `source` `stopped_at` or `stable_dropoff`. It also adds the `arrival_delays` view (realized − scheduled per stop). It drops the unused per-snapshot `stop_arrival_facts.realized_at`. For an existing database apply it once the same way as 0001.

Each TU or VP snapshot is written in one transaction. Realtime sequences map to the schedule as documented in [stages.md](stages.md#stage-2-ingest-core-orchestration-branch-thu-26--sun-29-nov-1721-h). A TU `stop_id` that disagrees with `stop_times` leaves that stop unresolved. Replaying a snapshot changes no rows. Process each trip's TU snapshots in header order, because drop-off compares a snapshot with the trip's previous one.

```sh
# libpq variables as for the static refresh
uv run python -m processor --archive ~/grt-archive --day 2026-11-28   # replay UTC archive days
uv run python -m processor                                            # consume grt.tu and grt.vp
```

The stream consumer reads its own pending entries first, then new ones, and acknowledges each entry after its transaction commits.

```sql
-- Past day's realized delays at one stop
SELECT scheduled_at, realized_at, delay_seconds, route_id, source
FROM arrival_delays
WHERE stop_id = '<stop_id>' AND realized_at > now() - interval '1 day'
ORDER BY scheduled_at;
```

## Ingest latency

**Definition.** *Ingest latency* of a realtime snapshot is the time from when the recorder fetched it to when the processor's transaction that wrote its rows to TimescaleDB committed:

```
ingest latency = committed_at − fetched_at
fetched_at   = fetch_unix_ms (the archive file name), taken just before the HTTP request
committed_at = processor wall clock right after COMMIT returned (the connection is autocommit,
               so process_snapshot's transaction has committed when it returns)
```

It covers the HTTP download, the archive write, the poller noticing the file and publishing it to Redis, the wait in the stream, and the processor's transaction. It is measured only on the live path (`python -m processor` reading `grt.tu` and `grt.vp`). Archive replays and `processor.backfill` are not timed, because there the gap measures how old the backlog is, not the pipeline.

**Storage.** Migration `0005_ingest_timings.sql` adds the hypertable `ingest_timings`, one row per live snapshot (bus/ION TU and VP). That is at most about 23k rows a day (four feeds, one fetch every 15 s), a few MB. Its key is `(feed_type, fetched_at)`, and the first commit wins: a redelivered entry doesn't overwrite it. Columns:

| Column | Clock | Meaning |
| --- | --- | --- |
| `fetched_at` | recorder | `fetch_unix_ms`, just before the HTTP request |
| `header_timestamp` | GRT | the snapshot's `header.timestamp` |
| `published_at` | Redis server | the millisecond part of the stream entry ID, set at XADD |
| `started_at` | processor | when the processor started on the entry |
| `committed_at` | processor | when COMMIT returned |
| `process_ms` | processor, monotonic | `started_at` to `committed_at`, immune to wall-clock steps |
| `predictions` | | TU only: `stop_arrival_facts` rows with a prediction stored for this snapshot |

Recording a timing never stops ingest. The snapshot is already committed, so a failed insert only loses that measurement. If the table is missing (0005 not applied yet), the processor logs `ingest_timings missing` once and keeps ingesting without timings.

**Stages reported.** Percentiles don't add, so every stage gets its own percentiles.

| Stage | Formula | Clocks compared |
| --- | --- | --- |
| `end_to_end` (the ingest latency) | `committed_at − fetched_at` | recorder vs processor |
| `fetch_to_stream` | `published_at − fetched_at` | recorder vs Redis |
| `stream_to_start` | `started_at − published_at` | Redis vs processor |
| `process` | `process_ms` | processor only (monotonic) |
| `stream_to_commit` | `committed_at − published_at` | Redis vs processor |

`fetch_to_stream` includes the poller's rescan interval (`--watch` rescans every 15 s), so it and `end_to_end` are expected in seconds, not milliseconds. The millisecond-scale stages are `process` and `stream_to_commit`. When quoting a number, name the stage it comes from (for example "p99 stream-to-commit latency"); don't relabel a stage as end-to-end ingest latency.

**Clock caveats.**

- Only `process` uses a single clock. Every other stage subtracts timestamps taken by different processes.
- **Linux box:** the recorder, Redis and the processor all run in containers on one Linux kernel, so they share one wall clock. Only an NTP step during the window can distort a value.
- **Mac:** the recorder runs under launchd on macOS, while Redis and the processor run inside Docker Desktop's Linux VM. The VM clock is synced to macOS but can drift, especially after the Mac sleeps. So `fetch_to_stream` and `end_to_end` compare two different clocks there. `stream_to_start` and `stream_to_commit` stay within the VM.
- **Different hosts** (for example, a processor reading an archive another machine recorded) make `end_to_end` meaningless unless both clocks are NTP-synced. Even then the error is the clock offset, typically milliseconds but unbounded.
- The report counts negative values per stage (column `neg`). Any negative value is clock skew, and it means that stage's percentiles are not trustworthy for the window.
- After the stack restarts while the recorder kept running, the poller publishes the backlog and those snapshots show long `end_to_end` and `fetch_to_stream` times. That is real but is catch-up, not steady state. Report the whole window you name, including the tail, and state its dates.

**Arrival predictions.** One *arrival prediction* is one `stop_arrival_facts` row with a non-null `predicted_at`: a predicted arrival time for one upcoming stop of one trip, as published in one trip-update snapshot and joined to the schedule. GRT repeats a stop's prediction in every snapshot until the bus gets there, so this counts predictions processed, not distinct stop visits. Weekly counts also fall when the recorder host sleeps (README, Status), so always give the week.

**Applying the migration.** It only creates a new table (`CREATE TABLE IF NOT EXISTS`, `create_hypertable(..., if_not_exists => true)`), touches no existing table, and re-running it is a no-op. New databases get it automatically on first initialization. For an existing database apply it once to the database the processor writes. That is `GRT_DB` if it is set (for example `grt_backfill`), otherwise `POSTGRES_DB`; change `-d` below to match ([deploy runbook](deploy.md)):

```sh
docker compose -f docker-compose.prod.yml exec -T timescale psql -U grt -d grt -v ON_ERROR_STOP=1 < db/migrations/0005_ingest_timings.sql
```

The processor needs a restart to pick up the new code. Timings start with the first snapshot it commits afterwards; there is no history before that.

**Live view.** The processor also exports the `stream_to_commit`, `process` and `end_to_end` (fetch-to-commit) stages as Prometheus histograms for the local Grafana dashboard ([deploy.md](deploy.md), §12). Those percentiles are interpolated within buckets; quote figures from the report below.

**Report.** `grt-latency` is read-only (every query runs in a read-only transaction) and uses the libpq variables:

```sh
uv run grt-latency --since 2026-12-16 --until 2026-12-23            # all feeds, plus weekly predictions
uv run grt-latency --since 2026-12-16 --until 2026-12-23 --feed bus_tu --json
uv run grt-latency --no-weekly                                      # last 7 days, timings only
```

Dates are America/Toronto days and the range is `[since, until)`. Percentiles are nearest-rank, so each reported value was actually measured. The weekly table counts arrival predictions per Monday–Sunday week from `stop_arrival_facts` (all stored history, including backfill) and flags weeks the range cuts off as partial. On a large database that count scans the range's chunks, so prefer whole-week ranges. Against the production stack, run it inside the container: `docker compose -f docker-compose.prod.yml exec processor /app/.venv/bin/python -m quality.ingest_latency --since ... --until ...` (after `ops/box-up.sh` has rebuilt the image with this change).

## Backfill

Backfill replays several archives without touching them. `manifest` lists every realtime file, primary archive first, keeping one file per feed + fetch time and stopping at `--until-ms` (default now). `run` replays the manifest one UTC day at a time through the same per-snapshot code as `python -m processor --archive` and prints per-day counts. Load each archive's schedules first.

```sh
uv run python -m ingest.static_refresh --archive ~/grt-archive
uv run python -m ingest.static_refresh --archive ~/grt-archive-grokbot
uv run python -m processor.backfill manifest --archive ~/grt-archive --archive ~/grt-archive-grokbot \
    --out data/backfill/manifest-<date>.csv
uv run python -m processor.backfill run --manifest data/backfill/manifest-<date>.csv
```

## Running the publisher and tests

With the Compose Redis service running, run `uv run python -m ingest.poller --archive ~/grt-archive`. Each invocation scans the realtime and static archives once and creates the processor consumer group on each of the four streams from ID 0-0. Consumers read with XREADGROUP and acknowledge with XACK after committing their work. Redis tracks published relative paths per stream. Use --watch for a continuous 15-second rescan. Keep the streams and their publication sets together in the same Redis database. Each database corresponds to one archive. A repeated pass picks up late-arriving files and skips published ones. Empty bodies (recorded with `bytes: 0`) and files that fail to decompress or parse are counted as `empty` or `unreadable`, added to `<stream>:skipped:v1`, and not retried. The archive files are left as recorded.

Run `GRT_TEST_COMPOSE=1 uv run pytest` for the full suite. The migration test uses the repository Compose file with its own temporary project, volume and container. Compose also applies the SQL automatically when initializing a new development database. For an existing Stage 1 volume, apply the migration once with `docker compose exec -T timescale sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'` reading stdin from `db/migrations/0001_contracts.sql`.

## Daily static refresh

The recorder already fetches both ZIPs every six hours. The refresh worker reads archived ZIPs, expands the service calendar and loads each distinct feed hash in one database transaction. It runs on startup and every 24 hours. Each worker mounts the archive read-only.

With the database migration applied, start the local workers from the repository root. Set GRT_ARCHIVE_DIR to the archive root if it differs from ~/grt-archive.

```sh
docker compose -f docker-compose.yml -f docker-compose.ingest.yml up -d --build poller static-refresh
docker compose -f docker-compose.yml -f docker-compose.ingest.yml logs static-refresh
```

For a single import, set the usual libpq environment variables (PGHOST, PGUSER, PGDATABASE, PGPASSWORD) and run `uv run python -m ingest.static_refresh --archive ~/grt-archive`.

## Stage 5c model evaluation

Shared by the walk-forward harness (`model/eval/`), the core features (`model/features/core.py`) and the Wed 23 Dec tree. The code is `model/contracts.py`. Change it only on a contracts branch.

- **Lead time and cutoff.** Each scheduled visit is predicted at `cutoff = scheduled_at − LEAD_TIME_S`. `LEAD_TIME_S = 600` was frozen on 18 Dec 2026, before any scoring. The cutoff depends only on the schedule.
- **Availability.** A live-feed row is usable at a cutoff only if `available_at <= cutoff`. A realized arrival is available at `realized_arrivals.observed_at`, not `realized_at`. A GRT prediction (one `stop_arrival_facts` row with a non-NULL `delay_seconds`) is available at its snapshot's `header_timestamp`. A GRT prediction more than `GRT_MAX_STALENESS_S = 300` s old at the cutoff counts as missing.
- **Labels.** The primary comparison uses `arrival_delays` rows with `source = 'stopped_at'` (vehicle-observed). Delay is realized − scheduled, with the schedule in America/Toronto. GTFS-rt has no `delay` field.
- **Predictors** implement `fit(train, history, lead_time_s)` and `predict(visit, view)`. `predict` sees a `ScheduledVisit` (schedule only) and a `CutoffView`, never the label. It returns a delay in seconds, or `None` to abstain. Abstentions count against that predictor's coverage.
- **Core feature row** columns are `CORE_ROW_COLUMNS`: `CORE_KEY_COLUMNS` then `CORE_FEATURE_COLUMNS`, with `stop_sequence` (a key and a model input) kept once at its key position. Missing values are `None`.
