# Build stages

These stages are derived from [plan.md §9](plan.md#9-compressed-milestones-25-november--31-december-2026). A stage tagged **`[orchestration]`** is worked using the rules in [orchestration.md](orchestration.md). Its **Task** block below is what goes into the template's `## Task` section.

A stage tagged **`[branch]`** is worked on parallel git branches with merge gates, following [branching.md](branching.md). Its **Branch plan** below is a draft of the JSON plan that file requires.

**How `[orchestration]` was decided:** a stage gets the tag when it involves heavy execution that splits into parallel subtasks with clear boundaries, such as separate directories or a contract that can be pinned down first. It doesn't get the tag when it's small, strictly sequential, urgent enough that coordination would slow it down, or needs a human (credentials, DNS, launch posts).

**How `[branch]` was decided:** a stage gets the tag when it has two or more workstreams that can each own separate paths, or when it contains a risky or uncertain subproblem that deserves its own spike or test branch. Untagged stages use one ordinary `feat/` branch.

| Stage | Window | Orchestration | Branch | Why |
| --- | --- | --- | --- | --- |
| 0. Raw recorder | Wed 25 Nov (today) | — | — | Urgent, about 50 lines, and on the critical path. Coordination overhead would delay recording. *(Done.)* |
| 1. Scaffold + fetch CLI | 25–29 Nov | — | — | Light boilerplate with a single owner. Scaffolding touches every top-level path, so parallel branches would collide. |
| 2. Ingest core | 30 Nov – 6 Dec | **`[orchestration]`** | **`[branch]`** | The heaviest block: schema, poller, static refresh, processor, backfill. These split cleanly once the schema and stream contracts are fixed. The realized-arrival rule is uncertain enough to need a **spike** against the recorded archive. |
| 3. Tests, CI, watchdog | 7–13 Dec | **`[orchestration]`** | **`[branch]`** | Many independent test suites and alert rules, with only 4–6 hours of human time during exams. Proving that CI actually blocks a bad merge needs an **isolated test** branch that is designed to fail. |
| 4. API, map, observability, cutover | 14–20 Dec | **`[orchestration]`** | **`[branch]`** | API, frontend, and metrics share only the API contract. The 20 Dec static cutover is risky, so it gets a **spike** before any fix lands. |
| 5a. Deploy | 24–31 Dec | — | — | Sequential ops on a real host that need human credentials, DNS, and TLS. Done on one `feat/deploy` branch. |
| 5b. Baseline model + model card | 24–31 Dec | — | — | One sequential chain: labels, split, baseline, eval, card. |
| 5c. GBT model (stretch) | only if 5b justifies it | **`[orchestration]`** | **`[branch]`** | Feature pipelines and the walk-forward eval run in parallel. Whether a GBT beats the baselines is a hypothesis, so model work lives on **spikes** and is discarded if it doesn't win. |
| 5d. UW page polish + launch | 24–31 Dec | — | — | Light frontend work, and launch posts need a human. |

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

## Stage 2: Ingest core `[orchestration]` `[branch]` (30 Nov – 6 Dec)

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


**Branch plan (draft):** re-check against the repo before executing. `merge_evaluations` gets filled in at merge time.

```json
{
  "integration_branch": "stage/2-ingest-core",
  "branches_to_create": [
    {
      "name": "feat/s2-0-contracts",
      "type": "parallel_task",
      "base_branch": "stage/2-ingest-core",
      "purpose": "Pin the shared DB schema and Redis stream message shapes before fan-out.",
      "owned_paths_or_scope": [
        "db/migrations/0001_*",
        "common/contracts.py"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Hypertables for vehicle pings and stop arrival facts; versioned static tables",
        "Idempotency key (feed_type, header_timestamp, entity_id)",
        "Message dataclasses for grt.vp, grt.tu, grt.alerts, grt.static",
        "Merged into the stage branch before other branches are cut"
      ]
    },
    {
      "name": "feat/s2-1-poller",
      "type": "parallel_task",
      "base_branch": "stage/2-ingest-core",
      "purpose": "Parse archived/live payloads and publish them to Redis Streams with consumer groups.",
      "owned_paths_or_scope": [
        "ingest/poller/"
      ],
      "depends_on": [
        "feat/s2-0-contracts"
      ],
      "exit_criteria": [
        "Reads raw bytes only after the recorder has persisted them",
        "Unit tests for parse and publish pass"
      ]
    },
    {
      "name": "feat/s2-2-static-refresh",
      "type": "parallel_task",
      "base_branch": "stage/2-ingest-core",
      "purpose": "Daily static GTFS load into versioned tables, plus the max calendar_dates value used by the expiry alert.",
      "owned_paths_or_scope": [
        "ingest/static/"
      ],
      "depends_on": [
        "feat/s2-0-contracts"
      ],
      "exit_criteria": [
        "Loads both bus and ION zips from the archive",
        "Never overwrites an older version",
        "Scheduled daily"
      ]
    },
    {
      "name": "spike/s2-4-realized-arrival-rule",
      "type": "spike",
      "base_branch": "stage/2-ingest-core",
      "purpose": "Decide the realized-arrival rule (STOPPED_AT vs a stop dropping off after a stable prediction) using recorded data.",
      "owned_paths_or_scope": [
        "spikes/s2-4/ (analysis scripts and notes only)"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Rule evaluated on at least 2 recorded days",
        "Written rule plus 5 or more labelled fixture cases",
        "Finding promoted into feat/s2-3-processor; spike deleted"
      ]
    },
    {
      "name": "feat/s2-3-processor",
      "type": "parallel_task",
      "base_branch": "stage/2-ingest-core",
      "purpose": "Stream consumer: join RT to the static version in effect, compute delay, upsert arrival facts idempotently.",
      "owned_paths_or_scope": [
        "processor/ (excluding processor/backfill.py)"
      ],
      "depends_on": [
        "feat/s2-0-contracts",
        "spike/s2-4-realized-arrival-rule"
      ],
      "exit_criteria": [
        "delay = predicted - scheduled in America/Toronto",
        "Never joins to an expired static version",
        "Re-delivering a message leaves the row count unchanged"
      ]
    },
    {
      "name": "feat/s2-5-backfill",
      "type": "parallel_task",
      "base_branch": "stage/2-ingest-core",
      "purpose": "Replay ~/grt-archive from 25 Nov through the same processor code path.",
      "owned_paths_or_scope": [
        "processor/backfill.py"
      ],
      "depends_on": [
        "feat/s2-3-processor"
      ],
      "exit_criteria": [
        "Backfill from 25 Nov completes",
        "SQL query returns past-day delay for a UW stop"
      ]
    }
  ],
  "merge_evaluations": []
}
```

## Stage 3: Tests, CI, watchdog `[orchestration]` `[branch]` (7–13 Dec, exam-light)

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


**Branch plan (draft):** re-check against the repo before executing. `merge_evaluations` gets filled in at merge time.

```json
{
  "integration_branch": "stage/3-quality-ci",
  "branches_to_create": [
    {
      "name": "feat/s3-1-unit-property-tests",
      "type": "parallel_task",
      "base_branch": "stage/3-quality-ci",
      "purpose": "Unit tests and Hypothesis property tests (listed in plan \u00a75).",
      "owned_paths_or_scope": [
        "tests/unit/",
        "tests/property/"
      ],
      "depends_on": [],
      "exit_criteria": [
        "All tests pass locally",
        "Property tests cover delay identity, unique join keys, idempotency, no archive overwrite, timezone round-trip"
      ]
    },
    {
      "name": "feat/s3-2-replay-fixtures",
      "type": "parallel_task",
      "base_branch": "stage/3-quality-ci",
      "purpose": "Committed fixture pack of recorded .pb files, plus replay tests.",
      "owned_paths_or_scope": [
        "tests/replay/",
        "tests/fixtures/"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Fixture pack is small enough to commit",
        "Asserts row counts, known delays, and alerts firing on stale/empty/expired fixtures"
      ]
    },
    {
      "name": "feat/s3-3-quality-rules",
      "type": "parallel_task",
      "base_branch": "stage/3-quality-ci",
      "purpose": "Watchdog rules and webhook paging.",
      "owned_paths_or_scope": [
        "quality/"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Stale >90 s, missing vehicles, empty trip updates, parse errors, static expiry within 7 days, clock skew, stream lag, recorder heartbeat",
        "Expiry alert live by about 13 Dec"
      ]
    },
    {
      "name": "feat/s3-4-ci",
      "type": "parallel_task",
      "base_branch": "stage/3-quality-ci",
      "purpose": "GitHub Actions running lint, unit, property, and replay tests as required checks on main.",
      "owned_paths_or_scope": [
        ".github/workflows/"
      ],
      "depends_on": [
        "feat/s3-1-unit-property-tests",
        "feat/s3-2-replay-fixtures"
      ],
      "exit_criteria": [
        "Workflow is green on the stage branch"
      ]
    },
    {
      "name": "test/s3-5-ci-gate-proof",
      "type": "isolated_test",
      "base_branch": "stage/3-quality-ci",
      "purpose": "Deliberately corrupt a fixture to prove CI blocks the merge.",
      "owned_paths_or_scope": [
        "tests/fixtures/ (throwaway change)"
      ],
      "depends_on": [
        "feat/s3-4-ci"
      ],
      "exit_criteria": [
        "CI run fails as expected; link recorded in stage notes",
        "Branch discarded; never merged"
      ]
    }
  ],
  "merge_evaluations": []
}
```

## Stage 4: API, map, observability, cutover `[orchestration]` `[branch]` (14–20 Dec)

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


**Branch plan (draft):** re-check against the repo before executing. `merge_evaluations` gets filled in at merge time.

```json
{
  "integration_branch": "stage/4-serve-observe",
  "branches_to_create": [
    {
      "name": "feat/s4-0-api-contract",
      "type": "parallel_task",
      "base_branch": "stage/4-serve-observe",
      "purpose": "Pin response models for /vehicles, /stop/{id}, /health.",
      "owned_paths_or_scope": [
        "api/schemas.py"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Models merged into the stage branch before s4-1 and s4-2 are cut"
      ]
    },
    {
      "name": "feat/s4-1-api",
      "type": "parallel_task",
      "base_branch": "stage/4-serve-observe",
      "purpose": "FastAPI endpoints plus contract tests.",
      "owned_paths_or_scope": [
        "api/ (excluding schemas.py)",
        "tests/contract/"
      ],
      "depends_on": [
        "feat/s4-0-api-contract"
      ],
      "exit_criteria": [
        "Contract tests pass",
        "/health reports last poll age and DB connectivity"
      ]
    },
    {
      "name": "feat/s4-2-web",
      "type": "parallel_task",
      "base_branch": "stage/4-serve-observe",
      "purpose": "React + MapLibre live map and stop page.",
      "owned_paths_or_scope": [
        "web/"
      ],
      "depends_on": [
        "feat/s4-0-api-contract"
      ],
      "exit_criteria": [
        "Unofficial-project disclaimer and ECCC attribution shown",
        "Builds cleanly; works against the s4-1 API"
      ]
    },
    {
      "name": "feat/s4-3-metrics",
      "type": "parallel_task",
      "base_branch": "stage/4-serve-observe",
      "purpose": "Prometheus metrics (plan \u00a76) and Grafana dashboards.",
      "owned_paths_or_scope": [
        "common/metrics.py",
        "ops/prometheus/",
        "ops/grafana/",
        "metric hook lines only in ingest/ and processor/"
      ],
      "depends_on": [],
      "exit_criteria": [
        "p50/p99 ingest and write lag visible with real data",
        "No logic changes in ingest/ or processor/"
      ]
    },
    {
      "name": "spike/s4-4-static-cutover",
      "type": "spike",
      "base_branch": "stage/4-serve-observe",
      "purpose": "Load the post-20 Dec bus zip into a scratch DB; check trip_id overlap and joins; re-verify UW preset stop names.",
      "owned_paths_or_scope": [
        "spikes/s4-4/",
        "scratch database only"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Either the cutover is confirmed working or the needed fix is identified",
        "Any fix lands on fix/s4-5-static-cutover; spike deleted",
        "If GRT hasn't published a new zip, a loud alert is confirmed firing"
      ]
    }
  ],
  "merge_evaluations": []
}
```

## Stage 5a: Deploy (24–31 Dec)

Pick a VPS or Fly/Railway region near Ontario. Set up TLS, secrets in the host environment, daily backups of the archive and DB, and Timescale compression for data older than 14 days. Keep 21–23 Dec light: this is exam time, and 22 Dec is a birthday.

## Stage 5b: Baseline model + model card (24–31 Dec)

Train a mean-delay baseline over (route, stop, time-of-day bucket, weekday/weekend) on a time-held-out split, never a random one. Compare it against GRT's own prediction. Report MAE, median AE, and late/early tables at 3 and 5 minutes, sliced by ION 301 and the UW routes. Write a model card covering the dates, sample size, and holiday skew.

## Stage 5c: GBT model (stretch) `[orchestration]` `[branch]`

Run this stage only if 5b has enough clean labels for a walk-forward evaluation.

**Task:**
> Goal: a LightGBM delay model that beats both the mean baseline and GRT's prediction on a time-held-out window, or a documented decision not to ship it.
> Parallel subtasks: (1) weather features from ECCC citypage and climate-hourly; (2) headway and previous-vehicle delay features; (3) a walk-forward eval harness with a frozen split and an MAE ceiling test.
> Constraints: split by time only; don't use 24–31 Dec as the sole test set; don't oversell five weeks of data.


**Branch plan (draft):** re-check against the repo before executing. `merge_evaluations` gets filled in at merge time.

```json
{
  "integration_branch": "stage/5c-gbt",
  "branches_to_create": [
    {
      "name": "feat/s5c-1-walkforward-eval",
      "type": "parallel_task",
      "base_branch": "stage/5c-gbt",
      "purpose": "Frozen time-based split, walk-forward harness, and an MAE ceiling test. Useful even if the GBT is dropped.",
      "owned_paths_or_scope": [
        "model/eval/",
        "tests/model/"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Reproduces the 5b baseline MAE exactly"
      ]
    },
    {
      "name": "spike/s5c-2-weather-features",
      "type": "spike",
      "base_branch": "stage/5c-gbt",
      "purpose": "ECCC citypage and climate-hourly features.",
      "owned_paths_or_scope": [
        "model/features/weather.py"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Measured MAE delta reported; kept only if it helps"
      ]
    },
    {
      "name": "spike/s5c-3-headway-features",
      "type": "spike",
      "base_branch": "stage/5c-gbt",
      "purpose": "Scheduled headway and previous-vehicle / same-trip recent delay.",
      "owned_paths_or_scope": [
        "model/features/headway.py"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Measured MAE delta reported; kept only if it helps"
      ]
    },
    {
      "name": "spike/s5c-4-gbt-train",
      "type": "spike",
      "base_branch": "stage/5c-gbt",
      "purpose": "Train LightGBM using the features that earned their place.",
      "owned_paths_or_scope": [
        "model/gbt/"
      ],
      "depends_on": [
        "feat/s5c-1-walkforward-eval",
        "spike/s5c-2-weather-features",
        "spike/s5c-3-headway-features"
      ],
      "exit_criteria": [
        "Beats both the mean baseline and GRT's prediction on the held-out window, so it is promoted to feat/s5c-5-gbt",
        "Otherwise discarded and the outcome recorded in the model card"
      ]
    }
  ],
  "merge_evaluations": []
}
```

## Stage 5d: UW page polish + launch (24–31 Dec)

Build the "Is my bus late?" page with UW presets. Post the launch on X and in the README before 31 Dec. Freeze resume numbers from Grafana and the model card. Re-post on 11 Jan 2027.
