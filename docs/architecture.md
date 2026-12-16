# Architecture

Summarised from [plan.md §2](plan.md#2-architecture). Update this file when the design changes.

```
GRT GTFS-rt (poll ~30s) + GTFS static (refresh daily) + ECCC citypage
        |  write raw .pb / zip to disk (immutable archive)
        v
   Poller  -->  Redis Streams  -->  Stream processor
                                      |  join to static schedule
                                      |  delay = predicted/realized − scheduled
                                      v
                               Postgres + TimescaleDB
                                      |
                 +--------------------+--------------------+
                 v                    v                    v
         Data-quality             FastAPI              Nightly trainer
         watchdog + alerts        (live + predict)     (baseline and GBT)
                 |                    |
                 v                    v
         Prometheus / Grafana    React map + "Is my bus late?" UW page
```

## Components

All five run on one box under Docker Compose. Local and prod use the same compose file.

| # | Component | Responsibility | Key invariant |
| --- | --- | --- | --- |
| 1 | **Recorder / Poller** | Fetch the 5 RT endpoints every 15–30 s and the static zips daily. Write raw bytes and fetch time to the archive, then publish parsed messages to `grt.vp`, `grt.tu`, `grt.alerts`, `grt.static`. | Raw bytes are persisted **before** parsing, and archive files are never overwritten. |
| 2 | **Queue** | Redis Streams with consumer groups. | A crashed consumer resumes without double-counting. |
| 3 | **Stream processor** | Join RT to versioned static tables, write vehicle pings and per-stop arrival facts, and emit realized arrivals. | Upserts are keyed by `(feed_type, header_timestamp, entity_id)`. |
| 4 | **Storage + model** | Timescale hypertables for time series; plain Postgres for static GTFS (versioned by fetch date) and model metadata. A batch trainer uses a time-held-out split. | Never join RT to an expired static window. |
| 5 | **API + UI + watchdog** | FastAPI (`/vehicles`, `/stop/{id}`, `/health`), React map, quality alerts, Prometheus metrics. | `/health` reports last poll age and DB connectivity. |

## Key rules

- **Delay is computed, not read.** The feed sets no `delay` field, so delay is `arrival.time − scheduled` from `stop_times.txt`, joined on `trip_id` + `stop_sequence`/`stop_id`, with times in `America/Toronto`.
- **Realized arrival** happens when the vehicle is `STOPPED_AT` the stop, or the stop drops off the remaining trip-update list after the predicted time has been stable. Document and test this rule against recorded feeds.
- **Static versioning:** the bus window ends **25 Apr 2027** (it was 20 Dec 2026 until GRT's 30 Nov zip, then 3 Jan 2027 until the zips captured on 12 and 14 Dec 2026). Keep every static snapshot, and join each fact to the schedule that was in effect that day.
- **Backfill by replay:** the processor must be able to replay the raw archive from 25 Nov 2026.

## Repository layout (planned)

```
recorder/      raw .pb archive writer (Stage 0)
ingest/        poller, Redis publisher, static refresh
processor/     stream consumer, joins, realized-arrival rule, backfill
db/            migrations (Timescale hypertables, static tables)
quality/       watchdog rules and alert webhooks
api/           FastAPI app
web/           React + MapLibre frontend
model/         baseline and GBT training, eval, model card
tests/         unit, property, replay, contract; fixtures/ holds recorded .pb files
ops/           docker-compose, Prometheus, Grafana, deploy scripts
docs/
```
