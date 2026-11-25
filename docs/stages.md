# Build stages

These stages are derived from [plan.md §9](plan.md#9-compressed-milestones-25-november--31-december-2026). A stage tagged **`[orchestration]`** is worked using the rules in [orchestration.md](orchestration.md). Its **Task** block below is what goes into the template's `## Task` section.

**How the tag was decided:** a stage gets the tag when it involves heavy execution that splits into parallel subtasks with clear boundaries, such as separate directories or a contract that can be pinned down first. It doesn't get the tag when it's small, strictly sequential, urgent enough that coordination would slow it down, or needs a human (credentials, DNS, launch posts).

| Stage | Window | Tag | Why |
| --- | --- | --- | --- |
| 0. Raw recorder | Wed 25 Nov (today) | — | Urgent, about 50 lines, and on the critical path. Coordination overhead would delay recording. |
| 1. Scaffold + fetch CLI | 25–29 Nov | — | Light boilerplate with a single owner. |
| 2. Ingest core | 30 Nov – 6 Dec | **`[orchestration]`** | The heaviest block: schema, poller, static refresh, processor, backfill. These split cleanly once the schema and stream contracts are fixed. |
| 3. Tests, CI, watchdog | 7–13 Dec | **`[orchestration]`** | Many independent test suites and alert rules, with only 4–6 hours of human time during exams. Parallel agents are worth it here. |
| 4. API, map, observability, cutover | 14–20 Dec | **`[orchestration]`** | API, frontend, and metrics are independent surfaces that share only the API contract. |
| 5a. Deploy | 24–31 Dec | — | Sequential ops on a real host that need human credentials, DNS, and TLS. |
| 5b. Baseline model + model card | 24–31 Dec | — | One sequential chain: labels, split, baseline, eval, card. |
| 5c. GBT model (stretch) | only if 5b justifies it | **`[orchestration]`** | Feature pipelines (weather, headway, previous-vehicle delay) and the walk-forward eval can run in parallel. |
| 5d. UW page polish + launch | 24–31 Dec | — | Light frontend work, and launch posts need a human. |

**Never cut:** the recorder (Stage 0) or the static refresh before 20 Dec (Stage 2/4). If time slips, cut polish first, then the GBT.

---

## Stage 0: Raw recorder (today, before anything else)

- Fetch the 5 RT endpoints every 15–30 s and the static zips daily.
- Write immutable files, `~/grt-archive/rt/<feed>/<YYYY-MM-DD UTC>/<fetch_unix_ms>.pb.gz`, and record each fetch in `manifest/*.jsonl`. Full layout: [recorder/README.md](../recorder/README.md).
- Keep it running 24/7 (tmux, launchd/systemd, or an always-on box). If the machine sleeps, that data is lost for good.

**Done when:** the archive grows continuously and the README lists the URLs.

**Status:** done on 25 Nov 2026, about 2:56 PM. It runs as the LaunchAgent `local.grt.recorder`. Remaining risk: the laptop sleeping on battery with the lid closed. Move it to an always-on host when you can.

## Stage 1: Scaffold + fetch CLI (25–29 Nov)

- Repo layout, `docker-compose.yml` skeleton, Python project config.
- A CLI that fetches all feeds, writes raw files, and prints entity counts.
- If time allows, start on the Redis Streams publisher.

## Stage 2: Ingest core `[orchestration]` (30 Nov – 6 Dec)

**Task:**
> Goal: turn the raw archive into delay facts in TimescaleDB, and backfill from 25 Nov 2026.
> Repo: this repo; see docs/architecture.md (layout), docs/data-sources.md (schema facts), docs/plan.md §2, §4, §7.
> Contracts the orchestrator fixes first: DB schema in `db/` (hypertables for vehicle pings and stop arrival facts, versioned static tables) and the message shapes for Redis streams `grt.vp`, `grt.tu`, `grt.alerts`, `grt.static`.
> Parallel subtasks:
> 1. `db/` migrations: Timescale hypertables, static GTFS tables versioned by fetch date, and idempotency keys `(feed_type, header_timestamp, entity_id)`.
> 2. `ingest/` poller: fetch → archive → parse → publish to Redis Streams with consumer groups.
> 3. `ingest/` static refresh: a daily job that stores versioned snapshots and computes the max `calendar_dates` date for the expiry alert.
> 4. `processor/`: consumer that joins RT to the static version in effect, computes delay = predicted − scheduled (America/Toronto), applies the realized-arrival rule (`STOPPED_AT`, or stop dropped after a stable prediction), and does idempotent upserts.
> 5. `processor/` backfill: replay the raw archive through the same code path.
> Constraints: the feed has no `delay` field; the bus static window ends 20 Dec 2026; never join RT to an expired static version; never overwrite raw archive files; don't invent metrics.
> Acceptance: a SQL query returns the past day's delays for a UW stop, facts are backfilled from 25 Nov, and the static refresh job is scheduled.

## Stage 3: Tests, CI, watchdog `[orchestration]` (7–13 Dec, exam-light)

**Task:**
> Goal: a CI gate on `main`, plus a watchdog that pages on stale feeds and static expiry.
> Repo: this repo; see docs/plan.md §4 and §5. Fixtures come from recorded `.pb` files in the archive.
> Parallel subtasks:
> 1. Unit tests: protobuf parse, static load, delay join, stop matching, static cutover.
> 2. Hypothesis property tests: delay identity, unique join keys per snapshot, idempotent upserts, no archive overwrite, reversible America/Toronto ↔ Unix conversion.
> 3. Replay tests: a committed fixture pack. Assert row counts and known delays, and check that rules fire on stale or empty fixtures and on an expired static feed.
> 4. `quality/` rules: stale feed (>90 s), missing vehicles (learned baseline, wide tolerance at first), empty trip updates, parse errors, static drift or expiry (≤7 days), clock skew, stream lag, recorder heartbeat. Send alerts to a webhook.
> 5. `.github/workflows/`: lint, unit, property, and replay tests are required to pass before merge.
> Acceptance: a green CI badge, a failing fixture makes CI fail, and the expiry alert is live by about 13 Dec.

## Stage 4: API, map, observability, cutover `[orchestration]` (14–20 Dec)

**Task:**
> Goal: a shareable live map, real Grafana numbers, and a confirmed static cutover.
> Repo: this repo; see docs/plan.md §6, §8, §11.
> Contract the orchestrator fixes first: response models for `/vehicles`, `/stop/{id}`, `/health`.
> Parallel subtasks:
> 1. `api/` FastAPI endpoints and contract tests.
> 2. `web/` React + MapLibre live map and stop page, with the unofficial-project disclaimer and attribution.
> 3. `ops/` Prometheus metrics (ingest_lag, write_lag, entities/bytes ingested, errors, gauges, stream pending, archive age) and Grafana dashboards.
> 4. Static cutover check: confirm the post-20 Dec bus zip loads, re-verify the UW preset stop names, or fire a loud alert if GRT hasn't published it.
> Acceptance: a soft-launch URL, a Grafana screenshot showing measured p50/p99, and a successful refresh or a raised alert.

## Stage 5a: Deploy (24–31 Dec)

Pick a VPS or Fly/Railway region near Ontario. Set up TLS, secrets in the host environment, daily backups of the archive and DB, and Timescale compression for data older than 14 days. Keep 21–23 Dec light: this is exam time, and 22 Dec is a birthday.

## Stage 5b: Baseline model + model card (24–31 Dec)

Train a mean-delay baseline over (route, stop, time-of-day bucket, weekday/weekend) on a time-held-out split, never a random one. Compare it against GRT's own prediction. Report MAE, median AE, and late/early tables at 3 and 5 minutes, sliced by ION 301 and the UW routes. Write a model card covering the dates, sample size, and holiday skew.

## Stage 5c: GBT model (stretch) `[orchestration]`

Run this stage only if 5b has enough clean labels for a walk-forward evaluation.

**Task:**
> Goal: a LightGBM delay model that beats both the mean baseline and GRT's prediction on a time-held-out window, or a documented decision not to ship it.
> Parallel subtasks: (1) weather features from ECCC citypage and climate-hourly; (2) headway and previous-vehicle delay features; (3) a walk-forward eval harness with a frozen split and an MAE ceiling test.
> Constraints: split by time only; don't use 24–31 Dec as the sole test set; don't oversell five weeks of data.

## Stage 5d: UW page polish + launch (24–31 Dec)

Build the "Is my bus late?" page with UW presets. Post the launch on X and in the README before 31 Dec. Freeze resume numbers from Grafana and the model card. Re-post on 11 Jan 2027.
