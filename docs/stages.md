# Build stages

These stages are derived from [plan.md §9](plan.md#9-build-first-milestones-25-november--24-december-2026). At about 5–6 h/day, **the launch build targets Sun 6 Dec 2026**, and the public launch is **Mon 7 Dec**, while classes are still on. *Rescheduled Fri 4 Dec: the build slipped two days because no GRT work was done after Tue 1 Dec, so Stage 4, the deploy and the UW page had not started. Was: build done Fri 4 Dec, launch Sat 5 Dec.* The project still ends **Thu 24 Dec**: after the build, the remaining time is monitoring, the next bus schedule (the current one ends 25 Apr 2027), training and evaluating the gradient-boosted tree, and recording measured results. Hours come from the plan's day-by-day tables and are estimates, not a quota. A stage tagged **`[orchestration]`** is worked using the rules in [orchestration.md](orchestration.md). Its **Task** block below is what goes into the template's `## Task` section.

A stage tagged **`[branch]`** is worked on parallel git branches with merge gates, following [branching.md](branching.md). Its **Branch plan** below is a draft of the JSON plan that file requires.

**How `[orchestration]` was decided:** a stage gets the tag when it involves heavy execution that splits into parallel subtasks with clear boundaries, such as separate directories or a contract that can be pinned down first. It doesn't get the tag when it's small, strictly sequential, urgent enough that coordination would slow it down, or needs a human (credentials, DNS, launch posts).

**How `[branch]` was decided:** a stage gets the tag when it has two or more workstreams that can each own separate paths, or when it contains a risky or uncertain subproblem that deserves its own spike or test branch. Untagged stages use one ordinary `feat/` branch.

| Stage | Window | Hours | Orchestration | Branch | Why |
| --- | --- | ---: | --- | --- | --- |
| 0. Raw recorder | Wed 25 Nov | — | — | — | Urgent, about 50 lines, and on the critical path. Coordination overhead would delay recording. *(Done.)* |
| 1. Scaffold + fetch CLI | Wed 25 Nov | ~7 | — | — | Light boilerplate with a single owner. Scaffolding touches every top-level path, so parallel branches would collide. *(Done.)* |
| 2. Ingest core | Thu 26 – Sun 29 Nov | ~17–21 | **`[orchestration]`** | **`[branch]`** | The heaviest block: schema, poller, static refresh, processor, backfill. These split cleanly once the schema and stream contracts are fixed. The realized-arrival rule is uncertain enough to need a **spike** against the recorded archive. *(Done Mon 30 Nov, one day late.)* |
| 3. Tests, CI, watchdog | Sun 29 – Mon 30 Nov | ~8–9 | **`[orchestration]`** | **`[branch]`** | Many independent test suites and alert rules, packed into about a day and a half. Proving that CI actually blocks a bad merge needs an **isolated test** branch that is designed to fail. *(Done Mon 30 Nov, except live webhook paging, which needs a webhook URL.)* |
| 4. API, map, observability, cutover | Core: Sat 5 Dec (was Tue 1 – Thu 3 Dec); cutover check: when GRT publishes the next bus zip, before 25 Apr 2027 | ~6 core (was ~15–18; Grafana cut to a minimal panel or deferred); cutover check ~2–3 | **`[orchestration]`** | **`[branch]`** | API, frontend, and metrics share only the API contract. A static cutover is risky (the 30 Nov one brought a feed `start_date` bug), so the next one gets a **spike** before any fix lands. |
| 5a. Deploy | Sun 6 Dec (was Fri 4 Dec) | ~6, shared with 5d | — | — | Sequential ops: Aaron's Mac is the public host (awake-only) behind a Cloudflare Tunnel; the Linux box stack is the backup recorder (no VPS; everything free). Done on one `feat/deploy` branch. |
| 5b. Baseline model + model card | v0 Mon 7 Dec (was Sat 5 Dec); scoring in the harness Fri 18 – Mon 21 Dec; final Wed 23 Dec, card Thu 24 Dec | ~2 (v0), then shared with 5c | — | — | One sequential chain: labels, split, baseline, eval, card. |
| 5c. Gradient-boosted tree | Harness and features Fri 18 – Mon 21 Dec; train and benchmark Wed 23 Dec; model card Thu 24 Dec (preliminary); January in-term re-evaluation from Mon 11 Jan 2027 | Not yet estimated for 18–21 Dec; then shared with 5b wrap-up | **`[orchestration]`** | **`[branch]`** | Train a small tree and benchmark it against GRT and the historical baseline on the same held-out arrivals. |
| 5d. UW page polish + launch | Page Sun 6 Dec; launch Mon 7 Dec (was Fri 4 / Sat 5 Dec) | shared with 5a, plus ~1–2 launch | — | — | Light frontend work, and launch posts need a human. |

**Blocks between stages** (from plan §9):

| Block | Dates | Hours | Work |
| --- | --- | ---: | --- |
| Launch | Mon 7 Dec (was Sat 5 Dec) | ~3–4 | Public launch (Stage 5d) and baseline v0 (Stage 5b), with a model card marked *preliminary*. |
| After launch | Tue 8 Dec (was Sun 6 – Tue 8 Dec) | ~1 | Launch bug fixes, recorder health. No new features. |
| Exams, early | Wed 9 – Sun 13 Dec | ~2 | Recorder health and CI fixes; check new bus zips load. The 7-day expiry warning now fires about 18 Apr 2027. |
| Exams | Mon 14 – Thu 17 Dec | ~2–3 | Recorder health; polish. The bus schedule now ends 25 Apr 2027 (zips captured 12 and 14 Dec). If GRT publishes the next zip, run the Stage 4 cutover check. Last final: MATH135, Thu 17 Dec. |
| Model build | Fri 18 – Mon 21 Dec | not yet estimated | Stage 5c: walk-forward evaluation harness (`feat/s5c-1`), matched lead-time scoring for the baseline, GRT, and the tree, and the schedule and live-feed features. |
| Wrap-up | Tue 22 – Thu 24 Dec | ~4–6 | 22 Dec birthday, recorder check only. 23 Dec: train the tree and run the ION 301 / University of Waterloo Station comparison (Stages 5b–5c). 24 Dec: model card and frozen numbers, demo, README metrics, supported resume bullets. Before 24 Dec, confirm the expiry alert will keep running after the project ends (bus window ends 25 Apr 2027). The model result is labelled *preliminary*. |
| January re-evaluation | From Mon 11 Jan 2027 | not yet estimated | Planned, after the project end. Re-run the frozen Stage 5c harness on in-term January weekdays and replace the preliminary December figures in the model card. |
| **Total** | **25 Nov – 24 Dec** | **~56–65** | Was ~65–79. Build days are Thu 26 Nov – Tue 1 Dec and Sat 5 – Sun 6 Dec; Wed 2 – Fri 4 Dec had no GRT work. Excludes the 18–21 Dec model build, which has no hour estimate yet. |

**Never cut:** the recorder (Stage 0) or the static refresh (Stage 2/4; the bus window ends 25 Apr 2027). **Protect the 7 Dec launch next**, because term-time users are worth more than polish. If time slips, cut polish and optional model features before cutting time from the head-to-head evaluation. **No model work starts before Fri 18 Dec:** the deploy (Stage 5a) and the expiry alert take priority over it.

---

## Stage 0: Raw recorder (Wed 25 Nov)

- Fetch the 5 RT endpoints every 15–30 s and the static zips daily.
- Write immutable files, `~/grt-archive/rt/<feed>/<YYYY-MM-DD UTC>/<fetch_unix_ms>.pb.gz`, and record each fetch in `manifest/*.jsonl`. Full layout: [recorder/README.md](../recorder/README.md).
- Keep it running 24/7 (tmux, launchd/systemd, or an always-on box). If the machine sleeps, that data is lost for good.

**Done when:** the archive grows continuously and the README lists the URLs.

**Status:** done on 25 Nov 2026, in the afternoon. Once the Stage 5a host is live, its recorder is the primary archive. Until then, grokbot (`/workspace/grt-archive`, with a restart loop) and the Mac LaunchAgent `local.grt.recorder` are best-effort backups, and both can sleep. grokbot had gaps about 8:22 AM–12:49 PM, 1:57–4:13 PM, 6:02–7:51 PM, 7:59 PM–12:48 AM, 1:34–7:54 AM Toronto time over 5–6 December. Don't stop either one. If the newest `heartbeat.json` is more than 2 minutes old, restart the recorder before doing any feature work.

## Stage 1: Scaffold + fetch CLI (Wed 25 Nov, ~7 h)

- Repo layout, `docker-compose.yml` skeleton, Python project config.
- A CLI that fetches all feeds, writes raw files, and prints entity counts.
- If time allows, start on the Redis Streams publisher.

**Status:** done on 25 Nov 2026, in the evening. Includes `pyproject.toml` (uv), the package folders, `docker-compose.yml` (Redis and TimescaleDB, both healthy locally), `ingest/parse.py`, and the `grt-fetch` CLI. A live run fetched all 7 feeds: 0 of 7,852 bus stop-time updates had `delay` set, and the bus static window still ends 2026-12-20. `web/` and the remaining `ops/` services are created in the stages that build them (Stages 2–4). Stage 2 starts on Thu 26 Nov with the contracts.

## Stage 2: Ingest core `[orchestration]` `[branch]` (Thu 26 – Sun 29 Nov, ~17–21 h)

**Thu 26 Nov progress.** The `feat/s2-contracts` branch pins the TimescaleDB and Redis contracts and adds a one-pass realtime archive publisher. The full suite passed 18 tests, including migration on a fresh Compose database, a replay upsert, and recorded bus, ION, alerts and static round-trips. A local Redis smoke test published ten archived snapshots on the first pass and zero on the second. See [storage and stream contracts](contracts.md).

**Fri 27 Nov progress.** The contracts PR merged. Archive replay now publishes both realtime and static snapshots and initializes processor consumer groups on all four streams. A daily worker imports archived bus and ION ZIPs by feed and SHA-256. The distinct-version, replay and consumer group checks run with the Compose test suite. See [worker commands](contracts.md#daily-static-refresh).

The realized-arrival spike found 185 distinct trip-instance/stop-sequence observations with explicit STOPPED_AT in the first 20 bus position files from the local 25 Nov archive. The sampled vehicles omit stop_id, so resolve the sequence through the versioned schedule. The first stopped observation is an arrival estimate at polling resolution. Next, test coverage against trip updates and evaluate the stable-prediction/drop-off fallback before backfill. The grokbot archive copy remains pending.

**Sat 28 Nov progress.** PR #3 merged into `main` after `ruff` and the full Compose suite passed locally (19 tests; no GitHub Actions workflow exists until Stage 3). The s2-4 spike is closed and its finding re-implemented on `feat/s2-3-processor` as `processor/rule_eval.py`. The processor loads TU and VP snapshots into TimescaleDB with the rule below.

**Realized-arrival rule (final).** Measured with `uv run python -m processor.rule_eval ~/grt-archive <day> --mode <bus|ion>` on the Mac archive for 26 and 28 Nov UTC (the two complete days; 27 Nov has sleep gaps). Every realtime sequence is first mapped to the schedule's `stop_sequence`:

| Feed | Static `stop_sequence` | Evidence |
| --- | --- | --- |
| bus TU | realtime value | TU `stop_id` matches `stop_times` at the same sequence for 99.9% of sampled updates |
| ION TU | realtime value − 1 | ION schedule counts from 0, realtime from 1; TU `stop_id` matches at −1 for every sampled update |
| bus and ION VP `STOPPED_AT` | `current_stop_sequence` − 1 | on 28 Nov the reported position is within 50 m of the stop at −1 for 98% of bus and 88% of ION first-stopped observations, and under 1% at the reported sequence |

For one trip instance (`start_date`, `trip_id`) and scheduled stop, in the static version in effect:

1. **STOPPED_AT.** The earliest `VehiclePosition` timestamp (header time if absent) with `current_status = STOPPED_AT` at that stop is the realized arrival (`source = stopped_at`). It overrides the fallback.
2. **Stable drop-off.** Otherwise, when the stop was in the trip's previous trip update but now sits before the first predicted stop while the trip is still in the feed, and its last two predictions differ by at most 30 s, the last prediction is the realized arrival (`source = stable_dropoff`).
3. **Otherwise** the stop has no realized arrival. Stops marked SKIPPED or NO_DATA never carry a prediction.

| Measure | bus 26 Nov | bus 28 Nov | ION 26 Nov | ION 28 Nov |
| --- | ---: | ---: | ---: | ---: |
| Stops dropped while trip present | 98,980 | 69,164 | 2,780 | 1,976 |
| …with a STOPPED_AT observation | 9.5% | 7.9% | 76.9% | 76.0% |
| …with a stable last prediction | 95.9% | 93.5% | 89.8% | 81.3% |
| Stable fallback within 30 s of STOPPED_AT | 95.8% | 97.5% | 80.0% | 79.3% |
| Unstable fallback within 30 s of STOPPED_AT | 46.2% (n=104) | 16.7% (n=54) | 75.1% | 70.6% |
| Drop-off header within 30 s of STOPPED_AT | 0.1% | 0.1% | 94.9% | 90.6% |

STOPPED_AT is too sparse for bus to be the only signal, so the stable drop-off carries most bus arrivals. Bus TU freezes the passed stop's time and keeps it about two minutes (median drop-off 129–132 s after STOPPED_AT), and 99.7% of last bus predictions are at or before the drop-off header. Requiring stability removes the few large bus errors. The fallback's agreement is measured only where STOPPED_AT also exists, which is a biased subset. Re-run `rule_eval` on the merged archive before quoting any figure. The archive had 1 unreadable bus and 5 unreadable ION snapshot files across these days. Replay skips and counts them, but `ingest.poller` still raises on them (follow-up in `ingest/`).

Replaying the Mac archive's 28 Nov UTC day into the local Compose database processed 9,709 snapshots. It skipped 41 empty HTTP 200 bodies (the manifest records `bytes: 0`) and 1 corrupt file. It wrote 466,353 trip-update rows, 188,331 vehicle-position rows, 10,852,899 stop facts and 65,988 realized arrivals in 16 min. A second pass left all four counts unchanged.

`tests/test_processor.py` replays a committed 5.5-minute window recorded on 28 Nov (`tests/fixtures/replay`, rebuilt by `tests/build_replay_fixture.py`) twice. It checks that row counts are unchanged, that delay matches `stop_times` in America/Toronto, that no fact joins a schedule outside its window, and that every realized arrival matches `rule_eval`.


**Mon 30 Nov: Stage 2 closed** (one day late; planned Sun 29 Nov). The processor (PR #4) and poller skip handling (PR #5) merged after the full Compose suite passed. The static expiry job and acceptance query (PR #6) merged the same way. The backfill code merged with this note.

- **Poller.** Empty bodies and files that fail to decompress or parse are counted as `empty` or `unreadable`, remembered in `<stream>:skipped:v1`, and never retried. `tests/test_poller.py` covers this.
- **Archive merge.** `processor.backfill manifest` lists every realtime file from `~/grt-archive` (primary, the Mac LaunchAgent) and `~/grt-archive-grokbot`, keeping the first archive's file on a duplicate feed + fetch time. Nothing under either archive is copied, linked or written. The manifest and its summary are in `data/backfill/manifest-2026-11-30.*` (local, gitignored), cut off at fetch time 1796073539322 (30 Nov 21:18 UTC). It holds 40,959 files and found no duplicates. The grokbot copy is still the one taken on 26 Nov (27 MB): it added 702 files on 25–26 Nov at about one poll per 10 minutes. A fresh copy of `/workspace/grt-archive` was not available from this Mac (`grokbot` does not resolve), so the merge should be re-run after the next copy.
- **Backfill.** `processor.backfill run` replayed 25–30 Nov through `processor.__main__.replay_paths`, the same per-snapshot code as `python -m processor --archive`, into the local Compose database. Counts are by UTC archive day: rows by feed header time, realized arrivals by the header that produced them. Skipped files are recorded as-is in the archive (empty bodies are `bytes: 0` in the manifest).

| UTC day | Files | Snapshots | Empty | Unreadable | TU rows | VP rows | Stop facts | Realized arrivals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 Nov (from 19:56) | 1,287 | 1,282 | 5 | 0 | 110,963 | 48,905 | 2,578,665 | 19,422 |
| 26 Nov | 9,983 | 9,930 | 47 | 6 | 719,999 | 293,481 | 16,478,512 | 98,171 |
| 27 Nov | 5,027 | 4,997 | 30 | 0 | 362,905 | 154,888 | 8,466,807 | 63,521 |
| 28 Nov | 9,751 | 9,709 | 41 | 1 | 466,353 | 188,331 | 10,852,899 | 66,799 |
| 29 Nov | 10,868 | 10,805 | 59 | 4 | 429,802 | 177,177 | 10,059,988 | 60,560 |
| 30 Nov (to 21:18) | 4,043 | 4,021 | 22 | 0 | 186,578 | 79,425 | 4,053,430 | 35,088 |

28 Nov has 811 more realized arrivals than the single-day load on 28 Nov: drop-offs just after midnight UTC now see the trip's previous snapshot from 27 Nov. Its other counts are identical. The database is 21 GB.

- **Known gaps** (fetch intervals over 2 minutes in the merged manifest, bus_tu; the other feeds match within a gap or two):

| UTC day | Gaps | Missing minutes | Longest |
| --- | ---: | ---: | ---: |
| 25 Nov | 9 | 105.6 | 24.3 |
| 26 Nov | 20 | 240.8 | 38.8 |
| 27 Nov | 27 | 810.9 | 61.0 |
| 28 Nov | 8 | 244.1 | 49.9 |
| 29 Nov | 6 | 91.7 | 59.6 |
| 30 Nov (to 21:18) | 29 | 783.8 | 52.3 |

The gaps follow the Mac sleeping. The grokbot copy only covered 25–26 Nov at this point. That run is superseded by the Tue 1 Dec re-run below.

- **Static expiry job.** The Compose `watchdog` service evaluates `static_expiry` from the versioned tables every 60 s. On the local database it computes bus_static 2026-12-20 and ion_static 2028-07-03, so the bus page first fires on 13 Dec.
- **Acceptance.** `quality/sql/uw_station_yesterday.sql` returns yesterday's realized delays at University of Waterloo Station (bus stops 1078/1223/1260/1262/1264 and ION 6004/6120). For 29 Nov it returned 325 rows: 210 bus (182 from STOPPED_AT), 55 northbound ION and 60 southbound ION.

**Tue 1 Dec: backfill re-run on the merged archive.** Aaron re-synced grokbot's `/workspace/grt-archive` to `~/grt-archive-grokbot` (5,773 files, 99 MB, recorder manifests 25 Nov – 1 Dec; nothing existing overwritten). `processor.backfill manifest` built `data/backfill/manifest-2026-12-01.*` (local, gitignored; the 30 Nov manifest is kept) with `~/grt-archive` first, cut off at fetch time 1796145913747 (1 Dec 17:25 UTC). It holds 48,712 files and found no duplicate feed + fetch time. Neither archive was written to.

The replay went into a fresh database, `grt_backfill`, built from `db/migrations` with both archives' schedules loaded, so no realized arrival computed across an old gap survives. The `grt` database still holds the 30 Nov run. Counts are by UTC archive day, defined as in the 30 Nov table.

| UTC day | Files | Snapshots | Empty | Unreadable | TU rows | VP rows | Stop facts | Realized arrivals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 Nov (from 19:56) | 1,287 | 1,282 | 5 | 0 | 110,963 | 48,905 | 2,578,665 | 19,422 |
| 26 Nov | 9,983 | 9,930 | 47 | 6 | 719,999 | 293,481 | 16,478,512 | 98,171 |
| 27 Nov | 5,620 | 5,589 | 31 | 0 | 391,032 | 166,906 | 9,132,711 | 67,329 |
| 28 Nov | 10,322 | 10,277 | 44 | 1 | 468,117 | 189,126 | 10,898,441 | 67,553 |
| 29 Nov | 11,576 | 11,510 | 61 | 5 | 432,931 | 178,461 | 10,138,474 | 61,610 |
| 30 Nov | 5,527 | 5,498 | 29 | 0 | 310,456 | 132,620 | 6,840,282 | 56,275 |
| 1 Dec (to 17:25) | 4,397 | 4,352 | 44 | 1 | 228,773 | 101,883 | 5,461,964 | 43,740 |

Total: 414,161 realized arrivals (369,452 stable drop-off, 44,709 STOPPED_AT); `grt_backfill` is 24 GB. 25–26 Nov match the 30 Nov run exactly, as expected, since that run already had grokbot's files for those days. The UW acceptance query for 30 Nov returns 424 rows.

- **Remaining gaps** (fetch intervals over 2 minutes, bus_tu; the other feeds agree within a gap or two):

| UTC day | Gaps | Missing minutes | Longest | Grokbot bus_tu files |
| --- | ---: | ---: | ---: | ---: |
| 25 Nov | 9 | 105.6 | 24.3 | 85 |
| 26 Nov | 20 | 240.8 | 38.8 | 90 |
| 27 Nov | 29 | 773.9 | 61.0 | 149 |
| 28 Nov | 9 | 241.9 | 49.9 | 143 |
| 29 Nov | 8 | 86.7 | 47.9 | 178 |
| 30 Nov | 41 | 791.9 | 50.5 | 204 |
| 1 Dec (to 17:25) | 25 | 545.3 | 59.6 | 140 |

Grokbot polls about once every 10 minutes, not every 15–30 s, so it splits the Mac's sleep gaps into ~10-minute gaps rather than closing them. Missing minutes barely change. 27 and 30 Nov still lack about 13 h of 15–30 s data, and 1 Dec about 9 h so far, but those hours now have a snapshot roughly every 10 minutes. Gaps with no file from either recorder remain: the longest is 24–61 min per day. Grokbot's poll interval needs checking if it is meant to be the 24/7 primary.

- **New bus schedule.** Both recorders fetched a new bus GTFS on 30 Nov (grokbot 21:22 UTC, Mac 22:13 UTC; same SHA-256). It runs 2026-11-30 to **2027-01-03**. ION is unchanged (ends 2028-07-03). Loaded into `grt` and `grt_backfill`, the expiry rule now computes 2027-01-03 for bus, so the 13 Dec page will not fire. The 20 Dec hard date in `CLAUDE.md` and `docs/plan.md` is left as-is pending Aaron's decision. *Fri 4 Dec: Aaron agreed; both now use 3 Jan 2027.* Realtime from 30 Nov 21:22 UTC joins the new version. *Tue 15 Dec: the recorder captured new bus zips on 12 and 14 Dec that run to **2027-04-25**. An offline check confirmed the static refresh's loader accepts the 14 Dec zip and the expiry rule computes 2027-04-25, so the alert fires about 18 Apr 2027.*
- **Known issue: wrong `start_date` on the switch night.** Between 04:00 and 07:00 UTC on 1 Dec (late evening of 30 Nov in Toronto), the bus feed sent `start_date = 20261201` for 22 trips that were running on the 30 Nov service day. Those trips also run on 1 Dec in the new schedule, so the join succeeds and 620 trip-stops get a delay of about −86,400 s. Some of the 565 realized arrivals on service date 1 Dec before 08:00 UTC come from these trips. No other hour shows this. Not fixed yet; the processor trusts the feed's `start_date`. *Corrected Sat 5 Dec: it also happened on the nights of 26 and 27 Nov (248,956 stop facts and 1,608 realized arrivals more than 12 h off in `grt_backfill`, across bus and ION). Fixed in PR #21: observations more than 12 h from schedule stay unresolved. The existing rows were deleted from `grt_backfill`, and a re-check found none left.*

**Task:**
> Goal: turn the raw archive into delay facts in TimescaleDB, and backfill from 25 Nov 2026.
> Repo: this repo; see docs/architecture.md (layout), docs/data-sources.md (schema facts), docs/plan.md §2, §4, §7.
> Contracts the orchestrator fixes first: DB schema in `db/` (hypertables for vehicle pings and stop arrival facts, versioned static tables) and the message shapes for Redis streams `grt.vp`, `grt.tu`, `grt.alerts`, `grt.static`.
> Parallel subtasks:
> 1. `db/` migrations: Timescale hypertables, static GTFS tables versioned by fetch date, and idempotency keys `(feed_type, header_timestamp, entity_id)`.
> 2. `ingest/` poller: fetch → archive → parse → publish to Redis Streams with consumer groups.
> 3. `ingest/` static refresh: a daily job that stores versioned snapshots and computes the max `calendar_dates` date for the expiry alert.
> 4. `processor/`: consumer that joins RT to the static version in effect, computes delay = predicted − scheduled (America/Toronto), applies the realized-arrival rule (`STOPPED_AT`, or stop dropped after a stable prediction), and does idempotent upserts.
> 5. `processor/` backfill: copy grokbot's archive (`/workspace/grt-archive`) to the Mac or host first, then replay the raw archive through the same code path.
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
      "purpose": "Copy grokbot's archive (/workspace/grt-archive) to the Mac or host, then replay it from 25 Nov through the same processor code path.",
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

## Stage 3: Tests, CI, watchdog `[orchestration]` `[branch]` (Sun 29 – Mon 30 Nov, ~8–9 h)

**Mon 30 Nov progress: Stage 3 closed, except live webhook paging.** Merged through PRs #7–#10, each one after the local Compose suite passed, and PR #10 also passed its first Actions run.

- **Unit and property tests** (`tests/test_delay_properties.py`, `tests/test_realized_rule.py`). SQL `gtfs_time` matches a UTC-arithmetic reference on random dates and times up to 30:00:00. Also covered: DST change days, times past 24:00:00, `delay_seconds = predicted − scheduled` through the processor, bus/ION sequence offsets, TU `stop_id` mismatches, stable versus unstable drop-off, SKIPPED stops, and the earliest STOPPED_AT overriding the fallback in any snapshot order. Hypothesis caught two bugs in the test reference itself: aware arithmetic within one zone, and ambiguous fall-back comparisons. Neither was a processor bug.
- **Replay tests** (`tests/test_processor.py`, `tests/test_replay_quality.py`) on the committed 28 Nov pack:
  - Pinned row counts (3,045 / 1,212 / 71,838 / 360) and four known delays, checked against an independent `stop_times` computation.
  - An expired bus schedule, and an expired version seen after the valid one. RT never joins an expired version.
  - A recorded empty 200 body is skipped, and `stale_feed` fires.
- **Watchdog** (`quality/watchdog.py`, Compose service `watchdog`, every 60 s). Rules: `stale_feed` (newest readable header > 90 s), `recorder_heartbeat` (> 120 s), `missing_vehicles` (under half the hour's 14-day median, once 3 days of history exist), and `static_expiry` (≤ 7 days). Each pages `GRT_ALERT_WEBHOOK` once on firing and once on resolve, and fires once on its test trigger (`tests/test_watchdog.py`). **Open:** no real webhook URL is configured yet, so live alerts are only logged.
- **CI** (`.github/workflows/ci.yml`). The `ci` job runs ruff, then unit (30), property (14) and replay (6) tests against Redis and TimescaleDB service containers. The first run on PR #10 passed in 1 min 55 s. Branch protection on `main` requires `ci` and applies to admins.
- **Gate proof** (`test/s3-5-ci-gate-proof`, PR #11). The branch corrupted one replay fixture. Run 46519641368 failed three replay tests, and GitHub reported the PR `BLOCKED`. The PR is closed and the branch deleted.

**Task:**
> Goal: a CI gate on `main`, plus a watchdog that pages on stale feeds and static expiry.
> Repo: this repo; see docs/plan.md §4 and §5. Fixtures come from recorded `.pb` files in the archive.
> Parallel subtasks:
> 1. Unit tests: protobuf parse, static load, delay join, stop matching, static cutover.
> 2. Hypothesis property tests: delay identity, unique join keys per snapshot, idempotent upserts, no archive overwrite, reversible America/Toronto ↔ Unix conversion.
> 3. Replay tests: a committed fixture pack. Assert row counts and known delays, and check that rules fire on stale or empty fixtures and on an expired static feed.
> 4. `quality/` rules: stale feed (>90 s), missing vehicles (learned baseline, wide tolerance at first), empty trip updates, parse errors, static drift or expiry (≤7 days), clock skew, stream lag, recorder heartbeat. Send alerts to a webhook.
> 5. `.github/workflows/`: lint, unit, property, and replay tests are required to pass before merge.
> Acceptance: a green CI badge, a failing fixture makes CI fail, stale-feed / static-expiry / recorder-heartbeat alerts page a webhook by Mon 30 Nov, and the 7-day expiry warning is confirmed live by about 13 Dec.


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
        "Alerts paging a webhook by Mon 30 Nov; 7-day expiry warning confirmed live by about 13 Dec"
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

## Stage 4: API, map, observability, cutover `[orchestration]` `[branch]` (core Sat 5 Dec, ~6 h, was Tue 1 – Thu 3 Dec; cutover check when GRT publishes the next bus zip, before 25 Apr 2027)

**Sat 5 Dec: Stage 4 core closed.** Built on `feat/s4-api` and `feat/s4-web` (not the `stage/4-…` integration branch, at Aaron's request). Both were merged after CI passed.

- **API (PR #17).** FastAPI `/vehicles`, `/stop/{id}` and `/health`. Models are pinned in `api/schemas.py` and `api/openapi.json`, and contract tests run against the 28 Nov replay fixture as a CI step. Migration `0003_api.sql` indexes `stop_times` by stop and `realized_arrivals` by time. Against `grt_backfill`, UW Station stops 1223, 6004 and 6120 return realized delays and upcoming predictions in 20–250 ms.
- **Map (PR #22).** React + MapLibre in `web/` on OpenFreeMap tiles. It shows live vehicles coloured by the delay at the next stop, a stop panel with UW presets checked against the current schedules, a `/health` freshness banner, and the disclaimer and attributions. CI type-checks and builds it. Checked end to end in headless Chromium against the live pipeline: 116 vehicles, and UW Station ION southbound with 3 upcoming and 1 recent arrival, with no console errors.
- **Live pipeline.** The Compose `poller` and `processor` run against `grt_backfill` (`GRT_DB`). The poller starts at `GRT_POLLER_SINCE_MS` = 1796507075347 (5 Dec 21:44 UTC), and earlier files went through the backfill. Fixes found on the way:
  - Unbounded Redis streams: a bus trip update is about 1.1 MB of JSON. Streams are now trimmed to about 500 entries (PR #20).
  - A processor crash loop on idle streams, caused by redis-py 8's 5 s socket timeout (PR #23).
  - The schedule refresh crash-looped on a 4 Dec maintenance page archived as a zip (PR #18).
  - The wrong-`start_date` guard (PR #21).
- **Gap backfill, 1–5 Dec** (`data/backfill/manifest-2026-12-05.*`, local). This used the Mac archive plus the grokbot copy, which ends 1 Dec. Same definitions as the 1 Dec table. 1 Dec is the whole day this time, and 5 Dec also includes rows the live processor wrote after 21:44.

| UTC day | Files | Snapshots | Empty | Unreadable | TU rows | VP rows | Stop facts | Realized arrivals | bus_tu gaps (min missing, longest) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 Dec | 7,343 | 7,285 | 56 | 2 | 532,307 | 231,584 | 12,351,877 | 82,021 | 567.5, 59.6 |
| 2 Dec | 5,292 | 5,259 | 33 | 0 | 304,729 | 135,220 | 7,020,996 | 56,787 | 782.6, 67.7 |
| 3 Dec | 2,908 | 2,894 | 12 | 2 | 247,753 | 105,688 | 5,786,893 | 48,330 | 1,077.5, 555.2 |
| 4 Dec | 1,869 | 1,860 | 5 | 4 | 188,226 | 82,555 | 4,127,290 | 40,193 | 1,219.2, 592.2 |
| 5 Dec (to 21:44) | 1,944 | 1,925 | 19 | 0 | 172,710 | 72,165 | 4,249,172 | 36,971 | 1,081.6, 63.5 |

The Mac archive missed most of 3–5 Dec while the Mac slept, with gaps of up to 9.9 h. Grokbot's copy for those days hasn't been synced. `grt_backfill` now holds 633,743 realized arrivals and is 35 GB. Next: deploy to an always-on host (Stage 5a), so the recorder and pipeline stop depending on the Mac being awake.

**Tue 15 Dec: bus schedule now ends 25 Apr 2027, and honest recorder coverage (PR #32, docs only).** The recorder captured new bus zips on 12 Dec (service 2026-12-07 → 2027-04-25) and 14 Dec (2026-12-14 → 2027-04-25). An offline check against archived copies confirmed that the static refresh loader accepts the 14 Dec zip and that the expiry rule computes 2027-04-25 for it. The 7-day expiry alert now fires about 18 Apr 2027, so the Stage 4 cutover check waits for GRT's next bus zip, due before 25 Apr 2027. **Not yet confirmed on the host:** whether the live database has loaded the December zips. Check that `python -m quality.status` shows `static.bus_static.service_end` = `"2027-04-25"` (see [deploy.md](deploy.md) for the expiry check). The README no longer says the recorder runs 24/7. It now gives the share of 30-second slots that have a recorded snapshot in the Mac's raw archive manifest from 25 Nov to 15 Dec (see [README.md](../README.md)). Nothing about the recorder's code or archive format changed.

**Tue 15 Dec: ingest latency measurement (`feat/ingest-latency`, PR #33).** Built on a single branch at Aaron's request, like the Stage 4 core, without Prometheus or Grafana. Migration `0005_ingest_timings.sql` adds the `ingest_timings` hypertable. The live processor writes one row per committed snapshot: recorder fetch time, Redis XADD time (from the entry ID), processor start and commit times, a monotonic processing duration, and the snapshot's prediction count. `uv run grt-latency --since … --until …` reports nearest-rank p50/p90/p99/max per stage and feed, plus weekly arrival-prediction counts from `stop_arrival_facts`. It is read-only. The definition, stages and clock caveats are in [contracts.md](contracts.md#ingest-latency). Ingest latency is fetch → commit, which includes the poller's 15 s rescan, so expect seconds; the millisecond stages are `process` and `stream_to_commit`. **No measured numbers yet:** the migration must be applied to the production database and the processor restarted, and timings only start after that.

**Tue 15 Dec: Prometheus + Grafana (`feat/monitoring`, PR #34).** Built on a single branch at Aaron's request. The poller, processor and API serve `/metrics` (prometheus_client) on unpublished ports 9811–9813, never through the proxy. Prometheus (90-day retention) and Grafana run in the compose profile `monitoring` on 127.0.0.1:9090 and 127.0.0.1:3000; they're on by default on the Mac and opt-in on the Linux box. The dashboard is provisioned from `ops/monitoring/`: feed freshness, throughput, predictions, p50/p99 stream-to-commit latency (the `ingest_timings` definition), stream lag, errors, and wall-clock uptime, where minutes with no data count as down. Metrics, panels and the uptime query are in [deploy.md §12](deploy.md#12-monitoring-prometheus--grafana-localhost-only). **No figures yet:** it starts collecting once Aaron runs the §12 commands on the Mac.

**Task:**
> Goal: a shareable live map, real Grafana numbers, and a confirmed static cutover.
> Repo: this repo; see docs/plan.md §6, §8, §11.
> Contract the orchestrator fixes first: response models for `/vehicles`, `/stop/{id}`, `/health`.
> Parallel subtasks:
> 1. `api/` FastAPI endpoints and contract tests.
> 2. `web/` React + MapLibre live map and stop page, with the unofficial-project disclaimer and attribution.
> 3. `ops/` Prometheus metrics (ingest_lag, write_lag, entities/bytes ingested, errors, gauges, stream pending, archive age) and Grafana dashboards.
> 4. Static cutover check: confirm the next bus zip (after the window ending 25 Apr 2027) loads, re-verify the UW preset stop names, or fire a loud alert if GRT hasn't published it.
> Acceptance (core, by Sat 5 Dec; was Thu 3 Dec): the map, API, and live delays work end to end locally. Grafana is cut to a minimal freshness/expiry panel on Sun 6 Dec, or deferred; the tunnel preview with classmates is optional.
> Acceptance (by Sun 20 Dec): a public URL (live since 7 Dec), a Grafana screenshot showing measured p50/p99, and either the next bus zip loaded or the expiry alert confirmed to page before 25 Apr 2027.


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
      "purpose": "Load the next bus zip (after 25 Apr 2027) into a scratch DB; check trip_id overlap and joins; re-verify UW preset stop names.",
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

## Stage 5a: Deploy (Sun 6 Dec; was Fri 4 Dec)

Hosts: Aaron's MacBook is the public host, and Aaron's Linux box runs the same stack as a backup recorder. No VPS was bought, because everything must be free. Public access is through a Cloudflare Tunnel from the Mac (the Linux box's network blocks tunnels): a no-account quick tunnel for now, whose URL changes on every restart, and a named tunnel on a free Cloudflare account for a stable hostname later. The Mac is awake-only: when it sleeps, the site is down and the Mac archive has gaps, while the Linux box keeps recording. On the Mac the existing launchd recorder stays the only writer of `~/grt-archive`, and the stack reads it. Set up secrets in the box's `.env`, daily backups of the archive and DB, and Timescale compression for data older than 14 days. Deploy the recorder, ingest, processor, API and expiry alert, and set `GRT_ALERT_WEBHOOK`. Runbook: [deploy.md](deploy.md). This must be live before the Mon 7 Dec launch.

## Stage 5b: Baseline model + model card (v0 Mon 7 Dec, was Sat 5 Dec; final Wed 23 Dec, card Thu 24 Dec)

Train a mean-delay baseline over (route, stop, time-of-day bucket, weekday/weekend) on a time-held-out split, never a random one. Compare it against GRT's own prediction. Report MAE, median AE, and late/early tables at 3 and 5 minutes, sliced by ION 301 and the UW routes. Write a model card covering the dates, sample size, coverage, and holiday skew. **v0 (Mon 7 Dec)** uses the roughly 12 days recorded so far and is marked *preliminary*; keep it off the resume. The Stage 5c harness (Fri 18 – Mon 21 Dec) scores it at the same lead time as GRT and the tree. **Final (Wed 23 Dec)** retrains on earlier archive days and is scored on the same held-out arrivals as the tree and GRT; the model card is written on Thu 24 Dec and marked *preliminary*. The January in-term re-evaluation (Stage 5c) re-scores it.

**Tue 8 Dec progress.** The v0 code landed a day late on `feat/s5b-baseline-v0`: `model/baseline.py` and the `grt-baseline` CLI. The CLI reads an explicit `--csv` export of `arrival_delays` or an explicit `--dsn`, opened read-only. There is no default source. Synthetic unit tests are in `tests/test_baseline.py`, and the template card is [model-card-baseline-v0.md](model-card-baseline-v0.md). No numbers have been computed yet. The card stays all placeholders until it is run on an export or a restored backup, not the live DB.

## Stage 5c: Gradient-boosted tree (harness Fri 18 – Mon 21 Dec; benchmark Wed 23 Dec; card Thu 24 Dec) `[orchestration]` `[branch]`

**Task**

No work on this stage starts before Fri 18 Dec, the day after the last final (MATH135, Thu 17 Dec). The deploy and the expiry alert come first. **Fri 18 – Mon 21 Dec:** build the walk-forward evaluation harness, matched lead-time scoring, and the schedule and live-feed features. **Tue 22 Dec:** recorder check only. **Wed 23 Dec:** train the tree and run the comparison. **Thu 24 Dec:** write the model card and freeze its numbers.

Train a small gradient-boosted tree and compare its MAE with GRT and the historical baseline on a fixed set of later arrivals. Prioritize ION 301 at University of Waterloo Station. Score all three at the same lead time against vehicle-observed arrivals and record coverage, sample size, dates, and errors in the model card. Keep the first run focused on features available from the schedule and live feed at prediction time. Explore weather and additional vehicle features after the first benchmark. Use a held-out window that includes in-term service where available. Classes end 8 Dec, so few in-term days are available to test on. Holiday service (24 Dec onward) must never be the only test data.

**Preliminary result (Thu 24 Dec):** the model card labels the December comparison *preliminary* and states its sample size, coverage, and train and test dates.

**January in-term re-evaluation (planned, from Mon 11 Jan 2027):** this is a planned step, not a fallback. After lectures resume, re-run the same frozen harness, lead time, and three predictors on held-out in-term January weekdays, training only on earlier days. Report holiday days as a separate slice. The current bus zips run through 25 Apr 2027, so January is covered. The January result replaces the preliminary figures in the model card and is the one the resume bullet uses.

**Branch plan (draft):** re-check against the repo before executing. `merge_evaluations` gets filled in at merge time.

```json
{
  "integration_branch": "stage/5c-gbt",
  "branches_to_create": [
    {
      "name": "feat/s5c-1-walkforward-eval",
      "type": "parallel_task",
      "base_branch": "stage/5c-gbt",
      "purpose": "Fri 18 – Mon 21 Dec: frozen time-based split and matched lead-time scoring for the historical baseline, GRT, and the tree.",
      "owned_paths_or_scope": [
        "model/eval/",
        "tests/model/"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Scores all three predictors on identical held-out arrivals with reported coverage"
      ]
    },
    {
      "name": "feat/s5c-5-core-features",
      "type": "parallel_task",
      "base_branch": "stage/5c-gbt",
      "purpose": "Fri 18 – Mon 21 Dec: schedule and live-feed features available at the prediction cutoff (route, stop, time of day, day of week, recent trip delay).",
      "owned_paths_or_scope": [
        "model/features/core.py",
        "tests/model/test_core_features.py"
      ],
      "depends_on": [],
      "exit_criteria": [
        "Builds one feature row per held-out arrival using only data available by the cutoff",
        "Tests show no feature reads data after the cutoff"
      ]
    },
    {
      "name": "spike/s5c-2-weather-features",
      "type": "spike",
      "base_branch": "stage/5c-gbt",
      "purpose": "Optional follow-up after the Wed 23 Dec benchmark, using ECCC citypage and climate-hourly features.",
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
      "purpose": "Optional follow-up after the Wed 23 Dec benchmark, using scheduled headway and previous-vehicle delay.",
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
      "purpose": "Wed 23 Dec: train and benchmark LightGBM with schedule and live-feed features available at the prediction cutoff, starting with ION 301 at University of Waterloo Station. Thu 24 Dec: model card.",
      "owned_paths_or_scope": [
        "model/gbt/"
      ],
      "depends_on": [
        "feat/s5c-1-walkforward-eval",
        "feat/s5c-5-core-features"
      ],
      "exit_criteria": [
        "Records the comparison and sample size in the model card",
        "Uses held-out results to decide whether to promote the model for serving"
      ]
    },
    {
      "name": "feat/s5c-6-january-reeval",
      "type": "parallel_task",
      "base_branch": "stage/5c-gbt",
      "purpose": "Planned, from Mon 11 Jan 2027: re-run the frozen harness on held-out in-term January weekdays and replace the preliminary December figures in the model card.",
      "owned_paths_or_scope": [
        "model/eval/reports/",
        "model card"
      ],
      "depends_on": [
        "feat/s5c-1-walkforward-eval",
        "spike/s5c-4-gbt-train"
      ],
      "exit_criteria": [
        "Same lead time and predictors as the 24 Dec run; trained only on days before the test window",
        "Test set is in-term January weekdays, with holiday days reported as a separate slice",
        "Model card reports sample size, coverage, and dates"
      ]
    }
  ],
  "merge_evaluations": []
}
```

**Fri 18 Dec progress (`stage/5c-gbt`).** The harness and core features are built. Nothing has been scored and no tree has been trained, so there are no figures yet.

- `feat/s5c-0-contracts` (added before fan-out, as [branching.md](branching.md) requires): `model/contracts.py` freezes `LEAD_TIME_S = 600` and `GRT_MAX_STALENESS_S = 300`. It fixes `cutoff = scheduled_at − lead` and the availability rule: realized arrivals at `observed_at`, GRT predictions at `header_timestamp`. A `CutoffView` hands out only rows available by the cutoff. The `Predictor` protocol's `predict` sees the schedule and the view, never the label. See [contracts.md](contracts.md#stage-5c-model-evaluation).
- `feat/s5c-1-walkforward-eval`: `model/eval/` holds the frozen split (`frozen_split.json`, test dates 3–22 Dec, one-day folds, at least 5 train days, period slices for fall term, exams, holiday and winter term). It scores the baseline, GRT, a schedule reference, and any `--predictor module:factory` on one matched set of `stopped_at` arrivals, with coverage, dates, MAE, median AE, late/early at 3 and 5 min, and ION 301 at UW Station and UW route slices. It reads CSV exports only. The export SQL in `model/eval/io.py` is for a restored backup, never the live DB. Run it with `uv run python -m model.eval --labels L.csv --grt G.csv --out report.json`.
- `feat/s5c-5-core-features`: `model/features/core.py` builds one row per visit (route, stop, stop sequence, local time of day, day of week, weekend flag, recent trip delay with its age and stops since). Hypothesis property tests show that rows don't change when post-cutoff data is added, removed or perturbed.
- Merge evaluations: all three branches passed scope (`git diff --stat`), offline `pytest`, conflict and clean-state gates before merging with `--no-ff`. CI runs on the stage PR.
- **Before Wed 23 Dec:** produce the two CSV exports from a restored backup and confirm the frozen split dates and lead time. The tree on `spike/s5c-4-gbt-train` plugs in via `--predictor`, and its `fit()` must reset state, because the harness refits the same instance every fold.

**Sat 19 Dec progress (`stage/5c-gbt`).** The harness, export and feature table are now turnkey for the restored-backup CSVs. Still nothing scored, no tree trained, no figures. Frozen split dates, lead (600 s) and staleness (300 s) unchanged.

- `feat/s5c-0b-row-columns` (contracts first): `CORE_ROW_COLUMNS` in `model/contracts.py` is the one feature-row column order (`stop_sequence` once, at its key position). `core.py` no longer dedupes locally; row order is unchanged.
- `feat/s5c-7-backup-export`: the export SQL now lives only in `model/eval/export.py` (`grt-export-eval`). It refuses a DSN without a dbname, the live names (`grt`, `$POSTGRES_DB`, `$GRT_DB`), a live `current_database()`, and any run without `--i-know-this-is-a-backup`. It reads in one read-only, repeatable-read UTC transaction and never overwrites a CSV. `--print-sql` prints the `PGTZ=UTC psql \copy` one-liners without connecting. Checked against `db/migrations/*.sql`: no mismatch (tables, view columns, `stop_arrival_facts.delay_seconds`, `gtfs_time(date, integer)`, join keys, output order). `tests/model/test_eval_export.py` re-checks this offline with a small migration parser, so schema drift fails CI. A `needs_db` round-trip runs only on CI's disposable database.
- `feat/s5c-8-features-cli`: `grt-features --labels labels.csv --out features.csv` (also `python -m model.features.core`) writes the core table with the `CORE_ROW_COLUMNS` header, at the spec's lead time, atomically, and never overwrites without `--force`.
- `feat/s5c-9-turnkey`: `frozen_split.json` is now package data (it was missing from the wheel) and `grt-eval`, `grt-features` and `grt-export-eval` are console scripts. `tests/model/test_pipeline_e2e.py` runs synthetic labels.csv + grt.csv through the feature CLI and the eval CLI. It checks row counts, column alignment, that rows don't change when post-cutoff labels are removed, that post-cutoff GRT rows change nothing, and that the report is strict JSON.
- Merge evaluations: all four passed scope, offline `pytest`, conflict and clean-state gates and merged `--no-ff`. Small out-of-scope edits: a one-line `docs/contracts.md` update (s5c-0b) and two help-text pointers to the export (s5c-9).
- `fix/s5c-10-test-db-jobs`: CI's property step failed twice with a TimescaleDB `DeadlockDetected` on `dimension_slice` in `test_processor_delay_identity` (an untouched processor test). This most likely came from the 0004 compression-policy jobs running in the fresh test database during the test's `TRUNCATE`. The `pg` fixture now unschedules those jobs after migrating (tests only; production migrations unchanged). CI was green afterwards.
- **Run order once a dump is restored into `grt_restore`** (docs/deploy.md §8; no need to stop the stack or switch `GRT_DB`): `uv run grt-export-eval --dsn "host=127.0.0.1 port=5432 user=grt dbname=grt_restore" --out-dir data/eval --i-know-this-is-a-backup`, then `uv run grt-features --labels data/eval/labels.csv --out data/eval/features.csv`, then `uv run grt-eval --labels data/eval/labels.csv --grt data/eval/grt.csv --out data/eval/report.json`. Unset `GRT_DB` for the export if it is set to `grt_restore`.

**Sun 20 Dec progress (`stage/5c-gbt`).** The tree is now a plug-in predictor and the report renders as markdown. Still no training on real data, no benchmark, no figures. Frozen split, lead (600 s) and staleness (300 s) unchanged.

- `feat/s5c-11-gbt-predictor`: `model/gbt/` holds `GbtPredictor` (`name = "gbt"`), loaded with `grt-eval --predictor model.gbt:make_predictor`. Every row, at fit and predict time, comes from `build_feature_row` through the visit's own `CutoffView`; the inputs are exactly `CORE_FEATURE_COLUMNS`. `fit()` resets state, fits the route/stop codes and the LightGBM booster on the fold's train rows only, and turns unseen routes or stops into missing values (a finite prediction, never an error). Defaults are untuned and set for small folds: `regression_l1` (MAE is the headline), 200 rounds, learning rate 0.05, 15 leaves, `min_data_in_leaf = max(1, min(20, n // 10))`, one thread, `deterministic=True`, fixed seeds. LightGBM and NumPy are in a new `ml` dependency group that `dev` includes, so `uv sync` and CI install them and the `--no-dev` ingest image does not (checked with `uv export --no-dev`). `tests/model/test_gbt_predictor.py` covers grt-eval end to end (baseline, grt, gbt and schedule on one matched set per slice), zero leakage when post-cutoff observations are added, removed or perturbed (at predict and at fit time), unseen categories, determinism and refit state reset.
- `feat/s5c-12-markdown-report`: `model/eval/markdown.py` renders a report as GitHub markdown (setup, totals, the priority slice first, then every slice and the folds). It only formats fields already in the report. `grt-eval --markdown report.md` writes it next to the JSON; `python -m model.eval.markdown report.json --out report.md` re-renders a saved report. `docs/model-card-5c.md` is the preliminary card template: every data, result and promotion cell is `TBD` until the Wed 23 Dec run.
- Merge evaluations: both branches passed the scope, offline `pytest`, conflict and clean-state gates and merged `--no-ff`. On the stage branch: 259 passed, 30 skipped (DB tests, offline), ruff clean.
- **Wed 23 Dec:** add `--predictor model.gbt:make_predictor --markdown data/eval/report.md` to the `grt-eval` command above. Any change to the tree's defaults must be chosen without looking at the test folds.

**Mon 21 Dec progress (`stage/5c-gbt`).** The Wed 23 Dec run and the Thu 24 Dec card are now turnkey on the Mac. Still no training on real data, no benchmark and no figures. The frozen split, lead (600 s) and staleness (300 s) are unchanged.

- `feat/s5c-13-compose-export`: `grt-export-eval --docker-compose FILE --dbname grt_restore` exports from inside the running `timescale` container with `docker compose exec -T ... psql`, streaming `COPY ... TO STDOUT`. TimescaleDB has no host port on the Mac, so the 19 Dec `--dsn "host=127.0.0.1 ..."` command doesn't work there. Before any subprocess runs, it refuses the live names (`grt`, `$POSTGRES_DB`, `$GRT_DB`), a missing confirmation flag, a missing compose file and existing outputs. A check session must then report `current_database() = grt_restore`, `transaction_read_only = on` (set through `PGOPTIONS`) and `TimeZone = UTC`, or nothing is written. Each file goes to `.partial`, has its header checked, then is linked into place; nothing is overwritten. `--print-sql --docker-compose` prints a `set -o noclobber` shell fallback. The `--dsn` path and its guards are unchanged. All tests use a fake `docker` binary.
- `feat/s5c-14-preflight`: `grt-eval --preflight --labels … --grt …` is a read-only check against the frozen split. It reports label and GRT row counts and date ranges, the number of `STOPPED_AT` rows, and the GRT rows whose key matches a test arrival. It also gives one line per frozen test date (3–22 Dec: eligible rows, train days, OK or the skip reason), the ION 301 at UW Station counts, and eligible rows per slice, with `WARNING:` lines for empty folds and slices. Exit 0 means READY. Exit 1 means NOT READY: no scoreable fold, no `STOPPED_AT` rows, or a holiday-only test set (the last added during the merge gate, because `grt-eval` refuses that case). Exit 2 means bad input or a refused flag combination; it never trains or writes, and the tests show it.
- `docs/s5c-15-card-tables`: [model-card-5c.md](model-card-5c.md) now has three marked blocks (Setup and totals, Slices, Folds) in exactly the shape `grt-eval --markdown` writes: the same headings, `SLICE_HEADERS`, slice order with the priority slice first, and rows `baseline`/`grt`/`gbt`/`schedule`. On Thu 24 Dec each block is replaced wholesale from `data/eval/report.md`. Every data, result and promotion cell is still `TBD`. `tests/model/test_model_card.py` fails if the generator's layout changes without a card update.
- `docs/s5c-16-wed-runbook`: the [Wed 23 Dec runbook](#wed-23-dec-runbook) below; [deploy.md §8](deploy.md#8-backups-and-restore) now links to it and is marked disaster-recovery only. The §8 helper is now a shell function, because zsh doesn't word-split `$D`.
- Merge evaluations: all four branches passed every gate and merged `--no-ff`. Scope: `git diff --stat` showed only the owned paths. Verification: offline `pytest` and `ruff`. Conflicts: `git merge-tree`. Clean state: no debug artifacts. On the stage branch after all merges: 325 passed, 30 skipped (DB tests, offline), ruff clean. The runbook commands (export → preflight → features → `grt-eval --predictor model.gbt:make_predictor --markdown`) were also run end to end on synthetic CSVs with a fake `docker`, along with the overwrite and `GRT_DB` refusals. No live DB, Redis or real data was touched.

**Thu 24 Dec progress (`stage/5c-gbt`).** Aaron's Mac was offline this morning, so the [Wed 23 Dec runbook](#wed-23-dec-runbook) hasn't run yet. There is still no training on real data, no benchmark and no figures, and every result cell in [model-card-5c.md](model-card-5c.md) is still `TBD`. The frozen split, lead (600 s) and staleness (300 s) are unchanged.

- `feat/s5c-17-apply-card`: `python -m model.eval.markdown data/eval/report.md --apply-card docs/model-card-5c.md` replaces the card's Setup and totals, Slices and Folds blocks between their `BEGIN`/`END` markers with the matching sections of the report, unchanged, and keeps everything outside them byte for byte. It refuses without writing on a missing, repeated, out-of-order, overlapping, indented or malformed marker, a missing or repeated report section, a marker inside the report, or a JSON report. It writes atomically (temporary file, then rename, mode kept), and a second run with the same report is a no-op. `--out` writes the result elsewhere and needs `--force` to overwrite. `tests/model/test_eval_apply_card.py` covers all of this on copies in `tmp_path`. `tests/model/test_model_card.py` now accepts a fully filled card (no `TBD` in any block, promotion decision recorded, generator layout unchanged) as well as the all-`TBD` template, and fails on a half-filled one. That keeps CI green once the real report is applied. Every card test also runs on an in-memory copy filled by the helper from the synthetic report.
- `docs/s5c-18-thu-wrapup`: the [Thu 24 Dec wrap-up checklist](#thu-24-dec-wrap-up-checklist) below the Wed runbook covers applying the report, the promotion decision, `grt-latency`, Prometheus/Grafana, recorder coverage, static refresh and the expiry alert for the 25 Apr 2027 bus zip, the README and resume metrics, merging PR #36, and what keeps running after today. The card's Results and Reproduction sections point to the helper and the checklist. These are prose-only changes outside the markers.
- Merge evaluations: both branches passed every gate and merged `--no-ff`. Scope: `git diff --stat` showed only the owned paths. Verification: offline `pytest` and `ruff`. Conflicts: `git merge-tree`. Clean state: no debug artifacts, no temp files. After both merges the stage branch has 386 passed, 30 skipped (DB tests, offline), and ruff is clean. No live DB, Redis, container or real data was touched.
- **Still for Aaron:** run the Wed 23 Dec runbook, then the Thu 24 Dec checklist.

**Fri 25 Dec follow-up (`stage/5c-gbt`, docs only).** Aaron's first try of the runbook on the Mac stopped before the restore, so there are still no real-data results and the card stays `TBD`. Three snags, now fixed in the [Wed 23 Dec runbook](#wed-23-dec-runbook) and the [Thu 24 Dec checklist](#thu-24-dec-wrap-up-checklist):

- LightGBM on Apple Silicon needs `brew install libomp` (free) before `uv run pytest` or `grt-eval`. This is in step 0.
- The `D()` helper had no `-p grt-prod`, but the live Mac stack is Compose project `grt-prod`. Both helpers now pass it, and step 1 exports `COMPOSE_PROJECT_NAME=grt-prod` so that `grt-export-eval --docker-compose`, which runs `docker compose` itself, reaches the same project.
- Step 2's `df` inside the container showed Docker Desktop's virtual disk (~275 GB free), while the Mac itself had ~20 GB free and a full restore needs ~57 GB (Aaron's readings on 24 Dec). Step 2 now decides by `df -h ~` and lists the safe cleanup commands. The new step 3-low restores the full schema but loads row data only for the chunks of `stop_arrival_facts`, plus the plain tables. That is everything `grt-export-eval` reads. It was verified on a scratch TimescaleDB 2.17.2/2.19.3 cluster with synthetic data (byte-identical export CSVs to a full restore); the caveats are listed in step 3-low. `pg_restore -t stop_arrival_facts` is a trap: it restores 0 rows without an error.
- GitHub Actions didn't start on PR #36 or PR #37 because the private repo's free minutes for December are used up (they reset 1 Jan 2027). Local results stand in until then and don't replace the CI merge gate.
- **Still for Aaron:** run step 2 again on the Mac to get `eval_only_restore`, then step 3-low if it fits with 10 GB to spare.

### Wed 23 Dec runbook

Copy-paste steps for the Wed 23 Dec real-data run on Aaron's Mac. They work in zsh (the macOS default) and bash. **The live stack stays up the whole time.** Don't run the `stop` line or `ops/box-up.sh` from [deploy.md §8](deploy.md#8-backups-and-restore) (that's disaster recovery), and don't set `GRT_DB=grt_restore` in `.env`. TimescaleDB has no host port on the Mac, so every database step runs inside the running `timescale` container through `docker compose exec`. Everything below reads or writes only `grt_restore`, never the live `grt`.

**0. Before you start.** The recorder heartbeat is fresh, the Mac is on AC power, and the checkout is current. The first line lets interactive zsh accept the trailing `# ...` comments below (it is off by default; bash ignores the line). **macOS prerequisite (once, free):** LightGBM needs the OpenMP runtime. Without it every model test and `grt-eval --predictor model.gbt:...` fails with an `OSError` about `libomp.dylib`, so run `brew install libomp` before `uv run pytest`:

```sh
setopt interactivecomments 2>/dev/null
brew list libomp >/dev/null 2>&1 || brew install libomp   # macOS only; Homebrew, free
cd ~/grt-deploy && ops/box-status.sh          # heartbeat < 2 min, containers up
cd ~/Desktop/coding/grt                       # your working checkout, not ~/grt-deploy
git fetch && git checkout stage/5c-gbt && git pull --ff-only
uv sync --locked
uv run pytest -q && uv run ruff check .       # offline; must pass before you go on
echo "GRT_DB=${GRT_DB:-unset}"                # if it says grt_restore: unset GRT_DB
```

**1. Helper and dump.** Use a shell function, not `D="docker compose ..."`, because zsh doesn't split `$D` into words. The live Mac stack runs as Compose project **`grt-prod`** (`ops/box-lib.sh` exports it), so the helper passes `-p grt-prod`. Without it, Compose takes the project name from the deploy checkout's compose file and `.env`, and that can be a different project (an older `name: grt` is the Mac's dev stack), so `exec` either fails or reaches the wrong database. `export COMPOSE_PROJECT_NAME=grt-prod` does the same for `grt-export-eval --docker-compose` and its `--print-sql` lines, which call `docker compose` themselves. If you open a new terminal, re-run the first two lines. The dump must be newer than 23 Dec 04:30 Toronto (`09:30Z` in the file name), so the 22 Dec service day is complete. If it's older (the Mac slept), take a fresh one with the normal backup script, which only runs `pg_dump`:

```sh
export COMPOSE_PROJECT_NAME=grt-prod
D() { docker compose -p grt-prod -f ~/grt-deploy/docker-compose.prod.yml "$@"; }
D ps timescale                                # must list grt-prod-timescale-1, running (healthy); else stop
DUMP=$(ls -t ~/grt-backups/db/grt-*.dump | head -1); echo "$DUMP"
# only if that stamp is before 20261223T0930Z:
(cd ~/grt-deploy && ops/backup.sh) && DUMP=$(ls -t ~/grt-backups/db/grt-*.dump | head -1); echo "$DUMP"
```

**2. Disk check (real Mac free space).** On macOS, Docker Desktop keeps every container's data in one sparse virtual disk file on the Mac's own disk. `df` *inside* a container reports that virtual disk's size limit (for example ~275 GB free), **not** what the Mac actually has left. `df -h ~` on the host is the limit that counts. If the Mac fills up during a restore, the live database's writes fail too, because it sits on the same virtual disk. The two size queries are read-only on the live `grt`:

```sh
df -h ~                                       # REAL free space on the Mac (Avail): this decides
D exec -T timescale df -h /var/lib/postgresql/data   # Docker's virtual disk limit only, not host space
D exec -T timescale psql -U grt -d grt -Atc "SELECT hypertable_name, pg_size_pretty(hypertable_size(format('%I.%I', hypertable_schema, hypertable_name)::regclass)) FROM timescaledb_information.hypertables ORDER BY 1"
D exec -T timescale psql -U grt -d grt -Atc "SELECT 'full_restore ' || pg_size_pretty(pg_database_size('grt')), 'eval_only_restore ' || pg_size_pretty(hypertable_size('stop_arrival_facts') + (SELECT sum(pg_total_relation_size(c.oid)) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r')::bigint)"
```

Pick by `df -h ~`'s Avail, keeping at least 10 GB spare for the live stack, which keeps writing:

- Avail ≥ `full_restore` + 10 GB: full restore, step 3.
- Otherwise, Avail ≥ `eval_only_restore` + 10 GB: the low-disk restore, step 3-low below.
- Otherwise: free space safely (below), then check again. If it still doesn't fit, **stop before any restore**. The card stays `TBD`, and the reason goes in the progress note.

Freeing space without touching the live stack. Build cache and dangling images are safe to remove. The next `ops/box-up.sh` just rebuilds more slowly:

```sh
docker system df                              # "Build Cache" and "Images" show what is reclaimable
docker builder prune -f                       # build cache only; running containers and volumes untouched
docker image prune -f                         # dangling (untagged) images only
df -h ~                                       # Docker Desktop may take a minute to hand space back
```

Never run `docker system prune --volumes`, `docker volume prune` or `docker compose down -v`. They can delete the live `grt-prod_timescale-data` volume or the dev `grt_*` volumes. Never delete `~/grt-archive`.

**3. Restore into `grt_restore` (no service stops).** `timescaledb_pre_restore()`/`post_restore()` affect only the database they run in. The last command unschedules `grt_restore`'s own compression jobs, so the copy stays static and doesn't take CPU from the live stack:

```sh
D exec -T timescale psql -U grt -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS grt_restore WITH (FORCE);" -c "CREATE DATABASE grt_restore;"
D exec -T timescale psql -U grt -d grt_restore -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS timescaledb;" -c "SELECT timescaledb_pre_restore();"
D exec -T timescale pg_restore -U grt -d grt_restore --no-owner < "$DUMP"
D exec -T timescale psql -U grt -d grt_restore -v ON_ERROR_STOP=1 -c "SELECT timescaledb_post_restore();" -c "SELECT alter_job(job_id, scheduled => false) FROM timescaledb_information.jobs WHERE job_id >= 1000;"
D exec -T timescale psql -U grt -d grt_restore -c "SELECT current_database(), min(service_date), max(service_date), count(*) FROM arrival_delays;"
```

The last line must say `grt_restore`, with a max service date of at least 2026-12-22. Write down nothing from it except "restore OK". The figures come only from the report.

**Watch the disk during any restore (3 or 3-low).** In a second terminal, run step 1's first two lines, then `while sleep 30; do df -h ~ | tail -1; done`. If Avail falls under 5 GB, abort from that terminal with step 7's `DROP DATABASE grt_restore WITH (FORCE)` line. `FORCE` ends the `pg_restore` session, and dropping the database frees its space.

**3-low. Low-disk restore: only what `grt-export-eval` reads.** The export SQL (`model/eval/export.py`) reads only the view `arrival_delays` (over `realized_arrivals`, `stop_times`, `trips` and `stops`), the tables `realized_arrivals` and `stop_times`, the hypertable `stop_arrival_facts`, and the function `gtfs_time()`. This variant restores the **whole schema**: every table, view, function, index, foreign key and the TimescaleDB catalog. It loads row data for everything except the chunks of the other hypertables (`vehicle_positions`, `trip_updates` and `ingest_timings`), which come back empty. Step 2's per-hypertable query shows how much that saves. **Don't use `pg_restore -t stop_arrival_facts`.** Hypertable rows live in chunk tables under `_timescaledb_internal` (`_hyper_<n>_<m>_chunk`, and compressed ones in `compress_hyper_<n>_<m>_chunk`), not in the parent table, and `-t` also skips views, functions and indexes. In a scratch test it restored `stop_arrival_facts` with 0 rows and no error, and the export then failed on the missing `arrival_delays` and `gtfs_time`. The filter below reads the chunk-to-hypertable map from the dump's own catalog, so the names always match the dump. Each `pg_restore` read streams the dump through the container and writes nothing to disk:

```sh
mkdir -p ~/grt-restore-eval && cd ~/Desktop/coding/grt
D exec -T timescale pg_restore --list < "$DUMP" > ~/grt-restore-eval/full.list
D exec -T timescale pg_restore -a -n _timescaledb_catalog -t hypertable -t chunk -f - < "$DUMP" > ~/grt-restore-eval/catalog.sql
uv run python - ~/grt-restore-eval/catalog.sql ~/grt-restore-eval/full.list > ~/grt-restore-eval/eval.list <<'PY'
import re, sys
cat, lst = (open(p).read() for p in sys.argv[1:3])
t = {}
for m in re.finditer(r"^COPY _timescaledb_catalog\.(\w+) \((.*?)\) FROM stdin;\n(.*?)^\\\.$", cat, re.M | re.S):
    cols = [c.strip() for c in m[2].split(",")]
    t[m[1]] = [dict(zip(cols, row.split("\t"))) for row in m[3].splitlines()]
ht = {h["id"]: h for h in t["hypertable"]}
keep = {i for i, h in ht.items() if (h["schema_name"], h["table_name"]) == ("public", "stop_arrival_facts")}
assert len(keep) == 1, "stop_arrival_facts hypertable not found in the dump"
keep |= {ht[i]["compressed_hypertable_id"] for i in keep} - {"\\N"}
chunks = {c["table_name"] for c in t["chunk"] if c["hypertable_id"] in keep}
n = 0
for line in lst.splitlines():
    m = re.search(r" TABLE DATA _timescaledb_internal (\S+) ", line)
    if m and m[1] not in chunks:
        line, n = ";" + line, n + 1
    print(line)
print(f"kept {len(chunks)} stop_arrival_facts chunks, skipped {n} other chunk data entries", file=sys.stderr)
PY
D exec -T timescale sh -c 'cat > /tmp/grt-eval.list' < ~/grt-restore-eval/eval.list
```

The script must print `kept N ... skipped M ...` with both numbers above 0. Then restore as in step 3, except that `pg_restore` gets `-L`:

```sh
D exec -T timescale psql -U grt -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS grt_restore WITH (FORCE);" -c "CREATE DATABASE grt_restore;"
D exec -T timescale psql -U grt -d grt_restore -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS timescaledb;" -c "SELECT timescaledb_pre_restore();"
D exec -T timescale pg_restore -U grt -d grt_restore --no-owner -L /tmp/grt-eval.list < "$DUMP"
D exec -T timescale psql -U grt -d grt_restore -v ON_ERROR_STOP=1 -c "SELECT timescaledb_post_restore();" -c "SELECT alter_job(job_id, scheduled => false) FROM timescaledb_information.jobs WHERE job_id >= 1000;"
D exec -T timescale rm -f /tmp/grt-eval.list
D exec -T timescale psql -U grt -d grt_restore -c "SELECT current_database(), min(service_date), max(service_date), count(*) FROM arrival_delays;" -c "SELECT count(*) > 0 AS facts_restored FROM stop_arrival_facts;"
```

Same check as step 3, plus `facts_restored` must be `t`. Then continue with step 4 unchanged. TimescaleDB caveats, stated plainly:

- **Verified on a scratch cluster only**, not on the real dump. The scratch cluster ran TimescaleDB 2.17.2 (the prod image's version) and 2.19.3, on PostgreSQL 17 rather than prod's 16. It used the repo's migrations, synthetic data with compressed and uncompressed chunks, and a dump piped through like `ops/backup.sh`'s. Both export queries returned byte-identical CSVs from the low-disk copy and a full restore, and `pg_restore` reported no errors.
- In this `grt_restore`, `vehicle_positions`, `trip_updates` and `ingest_timings` are empty, even though the catalog still lists their chunks (some marked compressed). That is fine for `grt-export-eval`, but don't use this copy for `grt-latency`, Grafana checks or disaster recovery.
- `ops/backup.sh` writes the dump through a pipe, so the dump has no data offsets and `pg_restore` reads it strictly in order. Keep `eval.list`'s line order: the filter only comments lines out with `;`.
- If `pg_restore` prints errors, stop. Drop `grt_restore` (step 7) and don't export from a partial copy.

**4. Export the two CSVs from `grt_restore`.** This runs `psql` inside the container in read-only UTC sessions. It reaches the `grt-prod` project only because step 1 exported `COMPOSE_PROJECT_NAME=grt-prod` (check with `echo $COMPOSE_PROJECT_NAME`). It refuses `grt`, `$POSTGRES_DB` and `$GRT_DB`, any session that isn't read-only, UTC and `grt_restore`, and any existing output file:

```sh
uv run grt-export-eval --docker-compose ~/grt-deploy/docker-compose.prod.yml --dbname grt_restore \
    --out-dir data/eval --i-know-this-is-a-backup
```

If `data/eval/labels.csv` already exists from an earlier try, use a new `--out-dir` (for example `data/eval-1223`) and the same directory below. Never delete or overwrite an export. Fallback if the command fails for a reason other than a refusal: `uv run grt-export-eval --print-sql --docker-compose ~/grt-deploy/docker-compose.prod.yml --dbname grt_restore --out-dir data/eval` prints `set -o noclobber` plus one `docker compose exec ... psql -c 'COPY ... TO STDOUT ...' > file` line per CSV. Run them from this checkout. Unlike the CLI, these lines don't clean up after a failure: if one fails, move the half-written file aside (don't overwrite it) or use a new `--out-dir`.

**5. Preflight (read-only, seconds).** It checks the CSVs against the frozen split. It trains nothing and writes nothing:

```sh
uv run grt-eval --preflight --labels data/eval/labels.csv --grt data/eval/grt.csv
echo "preflight exit $?"                      # 0 READY, 1 NOT READY, 2 input error
```

Exit 0 (`READY`) means continue, and any `WARNING:` lines go into the 23 Dec note. Exit 1 means stop: don't change the frozen split, dates, lead or staleness to make it pass. Write down the reason and keep the card `TBD`. Exit 2 means the CSVs are malformed: re-export to a new directory.

**6. Features and the benchmark.** `caffeinate -i` keeps the Mac awake while it runs:

```sh
uv run grt-features --labels data/eval/labels.csv --out data/eval/features.csv
caffeinate -i uv run grt-eval --labels data/eval/labels.csv --grt data/eval/grt.csv \
    --predictor model.gbt:make_predictor \
    --out data/eval/report.json --markdown data/eval/report.md > /dev/null
```

`data/` is gitignored; never commit the CSVs or the report. On Thu 24 Dec, apply `data/eval/report.md` to [model-card-5c.md](model-card-5c.md) with the helper in the [Thu 24 Dec wrap-up checklist](#thu-24-dec-wrap-up-checklist); don't paste by hand.

**7. Drop `grt_restore` and check the live stack.** Read the database name twice before pressing enter:

```sh
D exec -T timescale psql -U grt -d postgres -c "DROP DATABASE grt_restore WITH (FORCE);"
df -h ~                                       # real Mac free space is back (may take a minute)
rm -f ~/grt-restore-eval/*.list ~/grt-restore-eval/catalog.sql   # only if you used step 3-low
cd ~/grt-deploy && ops/box-status.sh          # heartbeat fresh, everything still up
```

### Thu 24 Dec wrap-up checklist

Copy-paste steps for Thu 24 Dec on Aaron's Mac, after the [Wed 23 Dec runbook](#wed-23-dec-runbook) has written `data/eval/report.md`. They work in zsh and bash. **Never invent, estimate or round a figure.** Every number comes from `report.md`, `grt-latency`, Grafana or `quality.status` output, together with its date window. Anything not measured stays a placeholder. Model figures are **preliminary** (December, exam-period skew) until the January re-evaluation replaces them. The live stack stays up the whole time, and nothing below stops or restarts it.

If the Wed run didn't happen, or preflight said NOT READY, skip steps 1–2. The card stays all `TBD`, and the reason goes in the progress note. Steps 3–6 still apply.

**1. Apply the report to the model card.** Run this in your working checkout, not `~/grt-deploy`. On macOS, `brew install libomp` (free) must already be done, as in the runbook's step 0. Otherwise LightGBM fails and the `uv run pytest` in step 2 fails with it. If you exported to another directory (for example `data/eval-1223`), use that path:

```sh
cd ~/Desktop/coding/grt && git checkout stage/5c-gbt && git pull --ff-only && uv sync --locked
uv run python -m model.eval.markdown data/eval/report.md --apply-card docs/model-card-5c.md
git diff --stat docs/model-card-5c.md          # only the card changes
git diff docs/model-card-5c.md                  # every change sits between a BEGIN and an END marker
```

The helper replaces the Setup and totals, Slices and Folds blocks between their `BEGIN`/`END` markers with the matching sections of `report.md`, unchanged. It keeps everything else and writes atomically. Running it again with the same report changes nothing. If it refuses (a missing or malformed marker, or a missing report section), it writes nothing. Fix the marker or re-render with `uv run python -m model.eval.markdown data/eval/report.json --out data/eval/report.md --force`. Don't paste tables by hand.

**2. Record the promotion decision, then test and commit.** In `docs/model-card-5c.md`, replace the `TBD` line under `## Promotion decision` with the decision and one sentence of reasoning, read from the priority slice (`ion_301_uw_station`) on the matched set. Suggested rule (your call): show `gbt` next to GRT only if its MAE there is lower than GRT's. Quote cells exactly as printed. Add a changelog line: `24 Dec 2026: blocks applied from data/eval/report.md (generated at <the card's "generated at" cell>); promotion decision recorded.` The card tests accept only an all-`TBD` card or a fully filled one with the decision recorded, so a half-filled card fails:

```sh
uv run pytest -q && uv run ruff check .
git add docs/model-card-5c.md && git commit -m "docs: fill the stage 5c model card from the 23 dec report"
git push                                        # updates PR #36; never add data/eval/*
```

**3. Ingest latency and weekly predictions (`grt-latency`).** TimescaleDB has no host port on the Mac, so this runs inside the processor container. It is read-only. Pick a named window that starts on or after the first stored timing:

```sh
export COMPOSE_PROJECT_NAME=grt-prod
D() { docker compose -p grt-prod -f ~/grt-deploy/docker-compose.prod.yml "$@"; }
D exec -T timescale psql -U grt -d grt -Atc "SELECT min(fetched_at), max(fetched_at), count(*) FROM ingest_timings"
D exec -T processor /app/.venv/bin/python -m quality.ingest_latency --since 2026-12-16 --until 2026-12-24
```

Move `--since` to the first full day the first query shows. Quote p50/p99 with the stage name (`stream_to_commit`, `process` or fetch → commit) and the window, as [contracts.md](contracts.md#ingest-latency) defines them.

**4. Prometheus and Grafana (localhost only).** These are the checks from [deploy.md §12](deploy.md#12-monitoring-prometheus--grafana-localhost-only):

```sh
curl -fsS http://127.0.0.1:9090/-/ready
curl -fsS http://127.0.0.1:3000/api/health
curl -s http://127.0.0.1:9090/api/v1/targets | python3 -c 'import json,sys; [print(t["labels"]["job"], t["health"]) for t in json.load(sys.stdin)["data"]["activeTargets"]]'
open http://127.0.0.1:3000                      # dashboard "GRT pipeline"
```

On the dashboard, set a named range that starts after monitoring first started (15 Dec or later) and ends now. Write down the uptime panels (wall-clock: minutes the Mac slept count as down), the entities/throughput panels and the predictions-per-week panel. Each one needs its range, and a screenshot is a good idea. For latency, quote `grt-latency` (step 3), not the interpolated panel percentiles.

**5. Recorder coverage, static refresh and the expiry alert.** These must keep working after today. The bus zip in use runs through **25 Apr 2027**, the 7-day alert fires about 18 Apr 2027, and the next bus zip must load before 25 Apr 2027:

```sh
cd ~/grt-deploy && ops/box-status.sh            # heartbeat < 120 s; static-refresh and watchdog Up; one archive writer
D exec -T watchdog /app/.venv/bin/python -m quality.status --archive /archive
D logs --tail=20 static-refresh                 # the --daily loop ran recently without errors
ops/smoke.sh "$(cat ~/grt-deploy-state/tunnel-url.txt)" --test-alert   # a [TEST] page arrives in Discord
```

`quality.status` must show `static.bus_static.service_end` = `"2027-04-25"` and `"healthy": true`. The smoke test must report `test_alert.delivered: true`. If `GRT_ALERT_WEBHOOK` isn't set yet, set a free Discord incoming webhook as in [deploy.md](deploy.md) before you leave. Without it, the 18 Apr 2027 expiry alert is only logged. Recorder coverage: only re-measure with the 15 Dec method (the share of 30-second slots with a recorded snapshot in `~/grt-archive/manifest/*.jsonl`, over a named window). If you don't re-measure, leave the README's dated 25 Nov – 15 Dec figure as it is.

**6. README metrics and resume bullets.** Fill the README metrics and the bullet placeholders in [plan.md §10](plan.md#10-metrics-for-resume-bullets-placeholders-only) only from steps 1–5. Each figure gets its source and window, for example `p99 stream_to_commit … ms (grt-latency, 16–23 Dec 2026)`. Label the model figures *preliminary (December; January in-term re-evaluation pending)*. Use "cutting arrival-time error by [Z%]" only if the matched comparison shows a reduction. Leave the user count unfilled unless you measured it. Commit with `docs:` and push.

**7. Merge PR #36** once the card is filled (or deliberately left `TBD` with the reason noted) and CI is green:

```sh
gh pr checks 36                                 # every check passes
gh pr merge 36 --merge                          # merge commit, so stage/5c-gbt lands --no-ff
```

If the checks never started because the private repo's free GitHub Actions minutes ran out (December 2026; they reset on 1 Jan 2027), don't buy minutes or add a credit card. Re-run the checks after the reset (`gh run rerun <run-id>` from `gh run list --branch stage/5c-gbt`), and merge once they are green. Until then, local `uv run pytest -q && uv run ruff check .` results are the only evidence, and they don't count as the merge gate.

`~/grt-deploy` doesn't need a pull or a restart for this merge. Stage 5c only adds offline model and eval code.

**After 24 Dec.** The live stack on the Mac keeps running: poller, processor, daily static refresh, watchdog (staleness and expiry alerts), API, proxy, tunnel, backups, Prometheus and Grafana. The archive writer keeps running too. Keep the Mac plugged in with the lid open, because every sleep is a recording gap that can't be recovered. **Mon 11 Jan 2027:** the planned in-term re-evaluation ([plan.md](plan.md#january-in-term-re-evaluation--from-mon-11-jan-2027-planned-after-the-24-dec-project-end)). It uses the same harness, lead (600 s), staleness cap (300 s) and predictors, with test dates on in-term January weekdays and training only on earlier days. Run it with a fresh dump through the Wed runbook and this checklist. It replaces the preliminary figures, keeps December and holiday as labelled slices, and is the only source for the final model resume bullet. Re-post the UW page when Winter term starts ([plan.md §11](plan.md#11-getting-real-users)). The user-count bullet can only come from measurements taken after that post.

## Stage 5d: UW page polish + launch (page Sun 6 Dec; launch Mon 7 Dec; was Fri 4 / Sat 5 Dec)

Build the "Is my bus late?" page with UW presets. Post the launch on X and in the README on Mon 7 Dec, the day before classes end. Freeze resume numbers from Grafana and the model card during the 24 Dec wrap-up; model figures stay preliminary until the January re-evaluation. Re-post on 11 Jan 2027.
