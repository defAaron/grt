# GRT / ION real-time transit pipeline — 25 Nov–24 Dec 2026 build plan

## Timeline change (Nov 25, 2026)

The timeline was compressed to finish by **24 December 2026**, not 31 December. Work is front-loaded: about 20–25 hours per week from 25 November through 8 December, so Stages 1–4 (scaffold and fetch CLI, ingest core, tests/CI, API, and the live map) land before finals. 9–23 December stays light (polish, tests, docs, README, the dashboard, and the 20 December static refresh). Wrap-up is 23–24 December: a demo, README metrics measured from real data, and resume-bullet finalization. At that point, the gradient-boosted model was a stretch goal because the dataset would be small (at most about four weeks).

**Second change (evening of 25 Nov):** the build is tightened further. Aaron has more time, about **5–6 hours a day**. Stages 2–4, deploy, and the UW page finish by **Fri 4 Dec 2026**, and the public launch is **Sat 5 Dec**, while classes are still on (they end 8 Dec) and students are riding GRT every day. The project still ends 24 Dec. After the build, the remaining time goes to monitoring, the 20 Dec static cutover (a date GRT sets, which can't move), retraining the baseline on the full archive, and freezing measured numbers.

**Third change (Fri 4 Dec): the build slipped two days.** No GRT work was done after Tue 1 Dec, so Stage 4 (planned Tue 1 – Thu 3 Dec), the deploy and the UW page (planned Fri 4 Dec) had not started by Fri 4 Dec. Stages 2 and 3 are closed, except live webhook paging. New schedule: **Sat 5 Dec** Stage 4 API and live map, local end-to-end (~6 h); **Sun 6 Dec** deploy and the UW page, **build done** (~6 h); **Mon 7 Dec** public launch and the preliminary baseline v0. Grafana is cut to a minimal freshness/expiry panel, or deferred. Dec 8 onward is unchanged (exams light, static cutover before 20 Dec, wrap-up 21–24 Dec), and the project still ends 24 Dec. The launch is still before classes end on 8 Dec, but with one weekday of term left instead of three.

**Fourth change (Fri 4 Dec): the bus schedule now ends 3 Jan 2027, not 20 Dec.** GRT published a new bus GTFS on 30 Nov (service 30 Nov 2026 – 3 Jan 2027), and both recorders captured it. The processor switched to it automatically, apart from one feed bug that night (wrong `start_date` on 22 trips; see stages.md). So the "20 Dec cutover" already happened. The new hard date, 3 Jan, falls after the 24 Dec project end. The 7-day expiry alert fires about 27 Dec. The 14–20 Dec block loses its cutover task: it becomes a check that any new zip loads, and before 24 Dec, a check that the alert will page over the break.

**Fifth change (Sun 6 Dec): the gradient-boosted model is a core milestone.** It starts earlier so it doesn't share 23–24 December with the demo, README metrics, and resume bullets. **Fri 18 – Mon 21 Dec** (after Aaron's last final, MATH135 on Thu 17 Dec): build the walk-forward evaluation harness (`feat/s5c-1`), matched lead-time scoring for the historical baseline, GRT, and the tree, and the schedule and live-feed features. **Tue 22 Dec** stays a birthday and recorder-check-only day. **Wed 23 Dec:** train the tree and run the ION 301 at University of Waterloo Station comparison. **Thu 24 Dec:** write the model card and freeze its numbers as part of wrap-up. **No model work starts before Fri 18 Dec.** Until then, the deploy (Stage 5a) and the expiry alert come first. Classes end 8 Dec, so December has few in-term days to test on. The 24 Dec result is therefore **preliminary**, and it is reported with its sample size, coverage, and dates. The **January in-term re-evaluation**, after lectures resume on Mon 11 Jan 2027, is a planned step, not a fallback.

**Sixth change (Tue 15 Dec): the bus schedule now ends 25 Apr 2027, not 3 Jan.** The recorder captured new bus zips on 12 Dec (service 7 Dec 2026 – 25 Apr 2027) and 14 Dec (service 14 Dec 2026 – 25 Apr 2027). An offline check on 15 Dec confirmed the static refresh's loader accepts the 14 Dec zip and that the expiry rule computes 25 Apr 2027 for it. The 7-day expiry alert now fires about 18 Apr 2027, so nothing about the schedule is due over the break, and the January in-term days are covered by the current zip.

## Problem and solution

**Problem:** GRT's live feed gives predicted bus and ION arrival times, but it doesn't say how late a bus is. Its own predictions can be off, and when the feed goes stale nobody gets warned. That leaves UW students guessing at stops.

**Solution:** a pipeline that records GRT's live feed every 30 seconds and works out real delays by comparing it to the schedule. It sends alerts when the data looks bad, and it trains a delay model to beat GRT's own predictions. You'd serve the results through an "is my bus late?" page for UW students.

## Forecast resume bullets (targets, not results)

The fleet and stop counts come from the Nov 25, 2026 feed. Everything in [brackets] is a target to replace with your measured number before you list it.

- Built a real-time transit pipeline (Python, Redis Streams, Postgres/TimescaleDB) that ingests GRT's live feed for 160+ buses and trains every 30s, processing [~X M] arrival predictions per week at [p99 < Y ms] ingest latency.
- Trained a gradient-boosted delay model on [N] weeks of recorded data, cutting arrival-time error by [Z%] (MAE) compared with GRT's own predictions on a time-held-out test set.
- Added data-quality alerts for stale feeds, missing vehicles, and expiring schedules, plus replay and property tests gating GitHub Actions CI, with [uptime %] over [N] weeks monitored in Prometheus/Grafana.
- Launched an "is my bus late?" page for UW students covering 2,271 stops, reaching [N] users in [N] days.

The second and fourth bullets matter most: beating GRT's own predictions and having real users are the numbers to chase.


For Aaron Dutta (UW Honours Math co-op, first year), targeting SWE internships from May 2027. Closes resume gaps in distributed systems, data pipelines, production ops/CI/observability with numbers, tests that gate builds, database internals, and published p99/throughput.

Peer references (from `/workspace/rs3/projects.md`): Aarjav Patni at Voltra (Python API in front of an S3-backed ETL pipeline, 200k+ records/day; Argo CD cut deploys from 20 hours to 5 minutes); Dylan Snelgrove at Cisco/Splunk (pipeline-failure triage, test pass rate 78% → 93%); Aarjav's Flux (streaming pipeline 1 → 13 img/s, measured latency/throughput/memory).

**Window: start today, Wednesday 25 November 2026; build done by Sunday 6 December, launch Monday 7 December (moved from Fri 4 / Sat 5 Dec on 4 Dec), project ends Thursday 24 December 2026.** This is about four weeks, not a Winter-term project and not a run through 31 December. Winter lectures start 11 January 2027. January holds the launch re-post and a **planned** in-term re-evaluation of the model (§7), not just a fallback.

**Do not invent production numbers.** Every count and byte size below was measured from live fetches on Wednesday 25 November 2026, about 1:58–2:00 PM America/Toronto, unless marked unverified.

---

## Constraints and academic calendar

Fall 2026 classes run through Tuesday 8 December 2026:

- COMMST223 — Tue/Thu 8:30
- MATH137 — Mon/Wed/Fri 9:30
- MATH135 — Mon/Wed/Fri 12:30
- CS135 — Tue/Thu 2:30

Official UW dates ([Important Dates](https://uwaterloo.ca/important-dates/undergraduate), [Final Examination Period 2026–2027](https://uwaterloo.ca/important-dates/undergraduate/2026-2027/final-examination-period), [Pre-examination study days 2026–2027](https://uwaterloo.ca/important-dates/undergraduate/2026-2027/pre-examination-study-days)):

- Classes end: 8 December 2026
- Pre-examination study day: Wednesday 9 December 2026
- Final examination period: **Thursday 10 December 2026 to Wednesday 23 December 2026**, including emergency days (students must be available the entire period)
- University holiday closure: 24–31 December 2026 ([Important Dates](https://uwaterloo.ca/important-dates/undergraduate))

Aaron turns 18 on 22 December 2026 — keep that day light. His personal exam timetable inside 10–23 December is unverified; treat those dates as exam-busy until he knows otherwise.

Hour budget is build-first: **about 5–6 hours a day from Thursday 26 November through Sunday 6 December** (Stage 0 and Stage 1 were done on 25 November; no GRT work 2–4 December), a launch day on 7 December, **light monitoring through classes' end and exams (8–23 December)**, and a **wrap-up on 23–24 December**. Campus is closed 24–31 December; the project ends on the 24th, with no 25–31 December work block.

---

## Critical path: keep recording, then backfill

There is **no public full-resolution historical GRT GTFS-rt archive**. The delay model, replay tests, and held-out evaluation all depend on raw snapshots you collect yourself.

**Stage 0 is done (25 November 2026, afternoon).** The recorder writes immutable `.pb.gz` files on a 15-second cycle and must stay up 24/7. Once the Stage 5a host is live, its recorder is the **primary archive**. Until then, grokbot (`/workspace/grt-archive`, restart loop included) and Aaron's Mac LaunchAgent `local.grt.recorder` are **best-effort backups**. Both can sleep. grokbot is not always-on: its archive has gaps (about 8:22 AM–12:49 PM, 1:57–4:13 PM, 6:02–7:51 PM, 7:59 PM–12:48 AM and 1:34–7:54 AM Toronto time over 5–6 December). Do not stop either. If the newest `heartbeat.json` is more than two minutes old, restart the recorder before any feature work.

When the join/realized-arrival logic lands (Sat 28–Sun 29 November, see §9), **replay this archive** to backfill labels from 25 November onward. Copy grokbot's `/workspace/grt-archive` to the Mac or the eventual host **before that backfill**, so the processor sees the full grokbot archive, not only the Mac backup. If the recorder had only started when the processor was finished, you would have thrown away the first week.

The bus static GTFS in the 25 November sample only covered service through 20 December 2026. GRT published the next window on 30 November (through 3 January 2027), and the daily auto-refresh loaded it. The zips captured on 12 and 14 December 2026 run through **25 April 2027**, so the 7-day expiry alert now fires about 18 April 2027. The next bus zip must load before 25 April 2027, long after the 24 December project end, so the refresh and the alert must keep running after the project ends. If they stop, delays can't be computed once the window ends. See §1.2.

---

## 1. Data availability (verified)

No API key and no registration were required. Unauthenticated `curl` returned HTTP 200 for every official GRT feed listed below. `Cache-Control: no-cache`. Content type for realtime feeds: `application/x-google-protobuf`.

Official docs and portals:

- GRT open data: https://www.grt.ca/about-grt/open-data/
- GTFS publishing tool (the "GTFS data downloads" link on that page): https://webapps.regionofwaterloo.ca/api/grt-routes/
- Region of Waterloo open data policy / licence: https://www.regionofwaterloo.ca/government-and-council/transparency-and-accountability/open-data/
- Region open data catalogue (ArcGIS): https://rowopendata-rmw.opendata.arcgis.com/
  - GRT stops: https://rowopendata-rmw.opendata.arcgis.com/datasets/grt-stops-2/explore
  - GRT routes: https://rowopendata-rmw.opendata.arcgis.com/datasets/grt-routes-2/explore
  - ION stops: https://rowopendata-rmw.opendata.arcgis.com/datasets/ion-stops-1/explore
  - ION routes: https://rowopendata-rmw.opendata.arcgis.com/datasets/ion-routes-1/explore
- Contacts: grtinfo@regionofwaterloo.ca (feeds), opendata@regionofwaterloo.ca (portal/policy)

### 1.1 GTFS-realtime URLs

All are GTFS-rt `FULL_DATASET` snapshots. Bus and ION vehicle-position and trip-update feeds used `gtfs_realtime_version` 2.0. The alerts feed used version `0.1` in this sample (worth treating as a quality flag).

| Feed | URL | Bytes (this sample) | Entities (this sample) |
| --- | --- | ---: | ---: |
| Bus vehicle positions | https://webapps.regionofwaterloo.ca/api/grt-routes/api/vehiclepositions/1 | 12,357 | 156 vehicles, all with lat/lon; 43 distinct `route_id`s |
| Bus trip updates | https://webapps.regionofwaterloo.ca/api/grt-routes/api/tripupdates/1 | 259,587 (later polls 256,760–257,824) | 368 trip updates (later polls 366); 8,461 `stop_time_update`s in the first snapshot; 52 `route_id`s |
| ION (LRT) vehicle positions | https://webapps.regionofwaterloo.ca/api/grt-routes/api/vehiclepositions/2 | 735 | 10 vehicles, all with lat/lon; route `301` |
| ION trip updates | https://webapps.regionofwaterloo.ca/api/grt-routes/api/tripupdates/2 | 6,501 | 20 trip updates; 191 `stop_time_update`s; route `301` |
| Service alerts (bus + ION) | https://webapps.regionofwaterloo.ca/api/grt-routes/api/alerts | 15 | 0 alert entities (empty feed at sample time) |

**Update frequency (observed, not a documented SLA).** The publishing tool UI shows "Will be updated again in N seconds" (9 seconds remaining when the HTML was fetched). In a 26-second poll of the live protobufs starting about 2:00 PM America/Toronto, the `header.timestamp` on bus vehicle positions, bus trip updates, and ION vehicle positions each jumped by **exactly 30 seconds** once, then held steady. Plan the poller around a 30-second cycle (poll every 15–30 seconds; alert if `header.timestamp` is older than ~90 seconds, i.e. three missed cycles). Re-measure after the first few days of continuous polling; do not treat 30 seconds as guaranteed.

**Important schema fact:** in this sample, **no `delay` field was set** on trip updates or on any inspected `arrival`/`departure` event. Predicted times are Unix `arrival.time` / `departure.time`. Compute delay yourself by joining those times to scheduled `arrival_time`/`departure_time` in static `stop_times.txt` on (`trip_id`, `stop_sequence` or `stop_id`). Trip updates include `trip_id`, `route_id`, `start_time`, `start_date`; most also include a `vehicle` descriptor. Occupancy was not present on vehicle positions in this sample.

These mid-afternoon counts are a snapshot, not a daily total. Night and weekend volume will be lower; peak-hour volume is unverified. Measure throughput in production.

### 1.2 GTFS static URLs

| Feed | URL | Zip bytes | Unzipped bytes | Contents (this sample) |
| --- | --- | ---: | ---: | --- |
| Bus static | https://webapps.regionofwaterloo.ca/api/grt-routes/api/staticfeeds/1 | 1,869,879 | 13,027,712 | 52 routes, 2,271 stops, 9,323 trips; `stop_times.txt` is 10,510,909 bytes; files dated 20 Nov 2026 10:56; `calendar_dates` only (no `calendar.txt`, no `feed_info.txt`); service dates **23 Nov 2026–20 Dec 2026** (28 unique dates) |
| ION static | https://webapps.regionofwaterloo.ca/api/grt-routes/api/staticfeeds/2 | 87,117 | 496,239 | 1 route (`301`, ION light rail, `route_type` 0); 32 stops; 473 trips; files dated 24–26 Jun 2026; service dates **5 Jul 2026–3 Jul 2028** |

The bus static window is short (~four weeks) and, in the 25 November sample, **ends 20 December 2026**. Refresh static feeds at least daily from the first week the processor exists. Alert when the maximum `calendar_dates` date is within 7 days. *Update 4 Dec: GRT published the next window on 30 November (service through **3 January 2027**), so the alert now fires around 27 December. Update 15 Dec: the zips captured on 12 and 14 December run through **25 April 2027**, so the alert now fires around 18 April 2027.* Before each window ends, confirm the next bus zip actually loads; keep versioned static snapshots so historical facts stay joined to the schedule that was in effect that day. Trip IDs will change across a cutover — do not join new realtime entities to an expired feed. When GRT will publish the window after 25 April 2027 is unverified; treat a missing refresh as a page-worthy alert, not a silent failure. Timezone in `agency.txt`: `America/Toronto`.

### 1.3 Licence (GRT / Region data)

Covered by the **Region of Waterloo Open Data Licence** as published at the policy page above (the page heading says v.2.0; the "About this Licence" section on the same page also says "This is version 1.0" — use the official page, not a third-party summary).

You may copy, adapt, and use the data commercially. Attribution is **not required**; if you choose to credit, the specified text is: `Contains information provided by the Regional Municipality of Waterloo under licence`. You must not imply official endorsement, misrepresent the data or its source, or use Region logos/trademarks. Data is licensed "as is." Put a short disclaimer on the public site: this is an unofficial student project, not affiliated with GRT or the Region.

### 1.4 Historical data

- **Static GTFS versions:** Mobility Database archives daily snapshots (bus feed mdb-3150, ION feed mdb-3151: https://mobilitydatabase.org/). Transitland also archives static versions (`f-dpwz-grandrivertransit~bus`, `f-dpwz-grandrivertransit~lrt`: https://www.transit.land/). Useful if you need older schedules, including later bus windows once they appear.
- **GTFS-realtime history:** no public full-resolution historical GRT GTFS-rt archive was found. Transitland documents a *latest* RT snapshot endpoint, not a historical replay API. **Record raw `.pb` files (and the fetch time) starting today, 25 November 2026.** That archive is the training set, the replay-test fixture source, and the only way to get a real held-out evaluation. Without it, the delay model cannot be trained on realized arrivals.

### 1.5 Weather (features for the delay model)

MSC GeoMet is public and required **no API key** in these fetches: https://api.weather.gc.ca/

Licence: [Environment and Climate Change Canada Data Services End-use Licence, v2.1.1 (August 2026)](https://eccc-msc.github.io/open-data/licence/readme_en/). Attribution is required, e.g. `Data Source: Environment and Climate Change Canada`. Do not alter weather alerts. Do not imply ECCC endorsement.

Verified endpoints:

- **Current conditions (citypage, Kitchener-Waterloo, id `on-82`):** https://api.weather.gc.ca/collections/citypageweather-realtime/items/on-82?lang=en&f=json — HTTP 200, 37,680 bytes. `lastUpdated` 25 Nov 2026 18:02:32 UTC. Station in the payload: Region of Waterloo Int'l Airport (YKF). Conditions at 18:00 UTC: 2.4 °C, RH 59%, wind ENE 22 km/h gusting 33, pressure 103.8 kPa. Best source for *live* features.
- **Hourly climate archive, station 6144239 (KITCHENER/WATERLOO, YKF):** https://api.weather.gc.ca/collections/climate-hourly/items?CLIMATE_IDENTIFIER=6144239 — HTTP 200; 145,448 records matched. When fetched mid-afternoon 25 Nov 2026, the newest row was **24 Nov 2026 23:00 America/Toronto**. Treat archive lag as real; use citypage (or SWOB, with care) for the current hour and climate-hourly for historical training once rows land.
- Daily climate for the same station is also published under `climate-daily`.

**SWOB caveat:** https://api.weather.gc.ca/collections/swob-realtime/items exists, and CYKF observations appear there, but a bbox query around YKF returned records dated 27 Oct 2026, and those properties included `Observational data provided by NAV CANADA. All rights reserved.` Prefer citypage + climate-hourly unless you confirm licence and freshness for SWOB.

---

## 2. Architecture

```
GRT GTFS-rt (poll ~30s) + GTFS static (refresh daily) + ECCC citypage
        |  write raw .pb / zip to disk (immutable archive)
        v
   Poller  -->  Redis Streams  -->  Stream processor
                                      |  join to static schedule
                                      |  compute delay = predicted/realized time − scheduled time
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

Five jobs, one box (Docker Compose):

1. **Poller** — fetch the five RT endpoints on the observed cycle; fetch static daily. Persist the raw protobuf/zip *before* parsing (replay + training). Publish parsed messages to Redis Streams (`grt.vp`, `grt.tu`, `grt.alerts`, `grt.static`).
2. **Queue** — Redis Streams with consumer groups, so a crashed processor resumes without double-counting after an idempotent upsert.
3. **Stream processor** — join RT to the loaded static tables; write vehicle pings and per-stop arrival facts into Timescale hypertables; emit realized arrivals when a vehicle is `STOPPED_AT` a stop or when a stop falls off the remaining trip-update list and the last predicted time has stabilized (document the rule and test it on recorded feeds). Replay the raw archive to backfill from 25 November.
4. **Storage + model** — Timescale for time-series; ordinary Postgres tables for static GTFS (versioned by fetch date) and model metadata. A batch job trains and evaluates a historical baseline and a gradient-boosted tree on a time-held-out split. See §7.
5. **API + UI + watchdog** — query API, small React map, quality alerts, Prometheus metrics.

This is the same shape as Voltra's "API in front of an ETL pipeline" and Flux's measured stage-by-stage pipeline, at campus scale.

---

## 3. Recommended stack (lean on what you already know)

| Piece | Choice | Why |
| --- | --- | --- |
| Poller, processor, model, API | **Python 3 + FastAPI** | You already use FastAPI/Flask; `gtfs-realtime-bindings`, pandas, scikit-learn / LightGBM all live here. One language for ingest and the model. |
| Queue | **Redis Streams** | You already used Redis at Magic Hour. Observed mid-afternoon volume is one ~260 KB trip-update snapshot plus a 12 KB vehicle snapshot every ~30 s — Kafka/NATS would add ops without helping the resume. |
| Database | **Postgres 16 + TimescaleDB** | You already know Postgres. Hypertables + compression are the "database internals" bullet (chunking, retention, `time_bucket` rollups). |
| Frontend | **React** | You already use it. Map via MapLibre (OpenStreetMap). Keep the UI thin: live map, one stop page, a quality/metrics strip. |
| Tests | pytest, Hypothesis, recorded `.pb` fixtures | Property tests + replay tests are what intern postings mean by tests that gate a build. |
| CI | GitHub Actions | Lint, unit, property, and replay tests must pass before merge. |
| Observability | Prometheus + Grafana + structured JSON logs | p50/p99 ingest lag, throughput, entity counts, alert rate. |
| Deploy | Docker Compose on Aaron's MacBook (public host, awake-only) behind a free Cloudflare quick tunnel; the Linux box stack as backup recorder | Decided Sun 6 December: everything must be free, so no VPS was bought. The Linux box's network blocks tunnels, so the Mac is the public host. The site is up only while the Mac is awake; the Mac's launchd recorder stays the only writer of its archive, and the Linux box keeps recording its own archive. `ops/box-up.sh` restarts everything after a wake (docs/deploy.md). |

Out of scope for v1 (see stretch): Kafka, Kubernetes, a public trip planner, native mobile.

---

## 4. Data-quality checks and alerts

Wire the stale-feed and static-expiry rules as soon as the processor exists (Sun 29 November), and have them paging by Mon 30 November. Page a webhook (Discord/Slack/email). Log every alert with the feed header timestamp.

- **Stale feed:** `now - header.timestamp` above 90 seconds (tune after you re-measure the cycle).
- **Missing vehicles:** bus or ION vehicle count drops below a *learned* time-of-day baseline (for example, a 14-day median minus a robust gap). Do not hard-code 156 or 10 — those were one mid-afternoon snapshot. Early in the archive, use a wider tolerance until you have enough days.
- **Empty or shrinking trip updates** during scheduled service hours.
- **Parse / schema errors:** protobuf fails to parse, required fields missing (`arrival.time`, `trip_id`, position). Alerts feed version staying at `0.1` is informational, not necessarily an error.
- **Static drift / expiry (hard date: 25 April 2027; was 20 December 2026 until GRT's 30 November zip, then 3 January 2027 until the zips captured on 12 and 14 December):** RT `trip_id`s not in the loaded static feed; max bus `calendar_dates` date within 7 days; static fetch hash unchanged when a new window was expected, or the fetch fails. Auto-refresh must succeed before the current window ends.
- **Clock skew:** feed header more than a few seconds in the future.
- **Processor lag:** Redis Stream lag (pending entries) above a threshold you measure once the pipeline is up.
- **Idempotency:** upserts keyed by `(feed_type, header_timestamp, entity_id)` so a retry does not double-count.
- **Recorder down:** a heartbeat or Healthchecks-style ping if the `.pb` archive has not grown for a few cycles — this matters most during exams, when you will not be watching the box.

---

## 5. Testing and CI

Tests gate merge on `main` in GitHub Actions. A failing replay or property test fails the build. Land the core suites Sun 29–Mon 30 November, using fixtures already recorded, and only fix or extend them after the launch.

- **Unit:** protobuf parse, static load, delay join (`predicted_or_realized_unix − scheduled_unix`), stop matching, static version cutover.
- **Property-based (Hypothesis):** delay identity; join keys are unique per snapshot; upserts are idempotent; a later header timestamp never silently overwrites a raw archive file; time-zone conversion America/Toronto ↔ Unix is reversible for civil times in the feed.
- **Replay tests:** commit a fixture pack of recorded `.pb` files (include the 25 Nov 2026 samples plus later days). A test replays them through the processor and asserts row counts, a few known trip delays, and that quality rules fire on a deliberately stale/empty fixture and on a static feed past its `calendar_dates` end. This is the closest equivalent to Dylan's "pipeline triage that raises the pass rate."
- **Contract tests:** API schema for `/stop/{id}`, `/vehicles`, `/health`.
- **Model eval test (if a model ships):** a frozen eval split and a maximum MAE ceiling, updated only when you intentionally change the model. Prevents silent regressions.

---

## 6. Observability (numbers you will publish)

Instrument the poller and processor. Grafana is cut for the build (decided 4 Dec): a minimal freshness/expiry panel on Sun 6 December if time allows, otherwise deferred until after launch. Whatever goes up stays up in production.

Must-have metrics (histograms + counters):

- `ingest_lag_seconds` — poll completion minus `header.timestamp`, p50/p99
- `write_lag_seconds` — Timescale commit minus `header.timestamp`, p50/p99

*Update 15 Dec: per-snapshot timings are stored in TimescaleDB (`ingest_timings`, migration 0005). `grt-latency` reports p50/p90/p99/max for ingest latency, defined as recorder fetch → processor commit, and for each stage, plus weekly arrival-prediction counts. `ingest_timings.header_timestamp` keeps the write-lag-vs-header view available. Definition and clock caveats: [contracts.md](contracts.md#ingest-latency). Quote any figure with its stage name and date window. Later on 15 Dec: self-hosted Prometheus and Grafana now run on the Mac, on 127.0.0.1 only (docs/deploy.md §12). They chart freshness, throughput, predictions, p50/p99 stream-to-commit latency, stream lag, errors and wall-clock uptime; `grt-latency` stays the source for quoted latency figures.*
- `entities_ingested_total` and `bytes_ingested_total` by feed
- `poll_errors_total`, `parse_errors_total`, `quality_alerts_total` by rule
- `vehicles_in_feed` and `trip_updates_in_feed` gauges, by bus vs ION
- `stream_pending_entries`
- `http_request_duration_seconds` for the API
- `raw_archive_age_seconds` — time since the last `.pb` write
- model `inference_seconds` and daily `mae_seconds` on the recent window (only once a model exists)

Throughput is `entities_ingested_total` over time — report it from Grafana, not from a guess. This is the Flux-style "measure every stage" move.

---

## 7. Delay model — be honest about four weeks of data

**Label (realized delay), not the agency's already-published prediction.** GRT trip updates already give predicted `arrival.time`. The resume-worthy problem is: predict *realized* arrival delay at a stop, then compare against (a) a simple baseline and (b) GRT's own GTFS-rt prediction, on a time-held-out test set.

Even with a recorder starting today, you will have at most about four weeks of raw feeds by 24 December, and clean realized-arrival labels only after the join rule exists (then backfilled by replay). Exam-period and holiday service may not match a normal term week (check GRT's official holiday service page; specific holiday schedules were not verified here). That is a short, seasonally skewed sample. **Do not oversell a model trained only on late November and December.**

- **Realized arrival:** define and test a rule (vehicle `current_status = STOPPED_AT` at `stop_id`, or the stop leaving the remaining trip-update list after the predicted time has been stable across snapshots). Record both the inferred arrival and the last GRT prediction.
- **Split:** by time, never random rows. Example: train on earlier recorded days, test on a later window that still includes in-term weekdays if you have them. Do not use only holiday dates (from 24 December onward) as the test set — holiday service would inflate or hide errors. Walk-forward if the label count allows it. Classes end 8 December, so in-term recorded service runs only 25 November – 8 December (with archive gaps; see stages.md). That leaves very few in-term test days. The December test window will be mostly exam-period service.
- **Historical baseline:** compute mean delay for (`route_id`, `stop_id`, time-of-day bucket, weekday/weekend) on the training window. Score it alongside the tree and GRT’s live predictions.
- **Core milestone — gradient-boosted tree:** train LightGBM or `sklearn.GradientBoostingRegressor` using route, stop, time of day, day of week, and recent trip delay available at prediction time. Build the evaluation harness and these features on 18–21 December, train and run the first held-out evaluation on 23 December, and write the model card on 24 December. Headway, previous-vehicle delay, and weather are optional follow-ups.
- **Head-to-head comparison:** prioritize ION 301 at University of Waterloo Station. At a lead time chosen before scoring, compare the tree, the historical baseline, and GRT on the same arrivals using only information available by the same cutoff. Use vehicle-observed `STOPPED_AT` arrivals for the primary comparison and report coverage. The 24 December result is always reported as **preliminary**, with sample size, coverage, and train and test dates.
- **Metric:** MAE in seconds, overall and sliced by route (especially ION 301 and UW campus buses 9, 13, 19, 30, 31, 201, 202 — *route usefulness for UW is a product choice, not a measured ridership claim*). Also report median AE and a late/early confusion table at a 3- and 5-minute threshold. State the train/test dates and the number of realized arrivals in the card.
- **January in-term re-evaluation (planned):** after Winter lectures resume on Mon 11 January 2027, keep recording and re-run the same frozen harness, lead time, and predictors on a held-out window of in-term January weekdays. Don't retune on the test window. Holiday service (24 December onward) must not be the only test data, so January in-term days are the main test set and any holiday days are reported as a separate slice. The bus zips captured on 12 and 14 December run through 25 April 2027, so January delays can be computed against them. The January result replaces the preliminary December figures in the model card.
- **Deliverables:** reproducible training and evaluation, a versioned model artifact, and a model card with dates, sample sizes, lead time, MAE for all three predictors, and limitations. Use the held-out results to decide whether to serve the tree alongside `grt_predicted_delay_seconds`.

---

## 8. Deployment

- Local and prod share the same `docker-compose.yml` (poller, processor, Redis, Timescale, API, Prometheus, Grafana, optional frontend).
- Production: Aaron's MacBook (free, awake-only; the site is down while it sleeps) behind a Cloudflare Tunnel, which handles HTTPS. Aaron's Linux box runs the same stack as a backup recorder. No VPS. No inbound ports, secrets in the box's gitignored `.env`, daily backups of the raw `.pb` archive and the database. Land this on **Sun 6 December**, before the Mon 7 December launch.
- Retention: keep raw feeds for the whole collection window (they are small: on the order of a mid-afternoon ~280 KB of RT payloads every 30 seconds, which will be lower overnight — *measure actual daily disk*). Compress Timescale chunks older than 14 days; keep rollups.
- Public site: unofficial-project disclaimer, Region and ECCC attribution as required, no GRT/Region logos.
- Health: `/health` checks last successful poll age and DB connectivity; that is also a quality alert source.

---

## 9. Build-first milestones (25 November – 24 December 2026)

Tightened on the evening of 25 November; rescheduled on Fri 4 December after a two-day slip (no GRT work after Tue 1 Dec). The build now finishes on **Sun 6 Dec** and the public launch is **Mon 7 Dec**, the day before classes end. Hours are estimates, not a quota. **Protect the launch date first**, because real users during term are worth more than polish. If a day slips, cut polish and optional model features before cutting time from the head-to-head evaluation. Never cut the recorder or the static refresh (the bus window now ends 25 April 2027). **No model work starts before Fri 18 Dec:** the deploy (Stage 5a) and the expiry alert take priority over it.

| Window | Dates | Hours | What ships |
| --- | --- | ---: | --- |
| Stages 0–1 | Wed 25 Nov | ~7 (done) | Recorder (grokbot, plus the Mac as backup), scaffold, compose, `grt-fetch` CLI |
| Stage 2 | Thu 26 – Sun 29 Nov | ~17–21 | Contracts, poller, static refresh, processor, realized-arrival rule, backfill from 25 Nov *(closed Mon 30 Nov)* |
| Stage 3 | Sun 29 – Mon 30 Nov | ~8–9 | Unit, property, and replay tests; CI gating `main`; alerts paging *(closed Mon 30 Nov, except live webhook paging)* |
| Slip | Wed 2 – Fri 4 Dec | 0 | No GRT work; Stage 4 not started |
| Stage 4 core | Sat 5 Dec (was Tue 1 – Thu 3 Dec) | ~6 | API and live map, local end-to-end. Grafana cut to a minimal freshness/expiry panel, or deferred |
| Stages 5a + 5d | Sun 6 Dec (was Fri 4 Dec) | ~6 | Deploy (TLS, backups, alert webhook) and the UW "Is my bus late?" page. **Build done.** |
| Launch | Mon 7 Dec (was Sat 5 Dec) | ~3–4 | Public launch and a preliminary baseline (Stage 5b v0) |
| After launch | Tue 8 Dec | ~1 | Launch bug fixes, recorder health |
| Exams, early | Wed 9 – Sun 13 Dec | ~2 | Recorder health; check the static refresh loads any new bus zip |
| Exams | Mon 14 – Thu 17 Dec | ~2–3 | Recorder health; polish; check any new bus zip loads (the 20 Dec cutover happened early, on 30 Nov; the zips captured 12 and 14 Dec run to 25 Apr 2027, so the expiry alert fires about 18 Apr 2027). Last final: MATH135, Thu 17 Dec |
| Model build | Fri 18 – Mon 21 Dec | not yet estimated | Walk-forward evaluation harness (`feat/s5c-1`), matched lead-time scoring for the baseline, GRT, and the tree, and the schedule and live-feed features (Stage 5c) |
| Wrap-up | Tue 22 – Thu 24 Dec | ~4–6 | 22 Dec recorder check only. 23 Dec: train the tree and run the ION 301 / University of Waterloo Station comparison. 24 Dec: model card, frozen numbers, demo, README metrics, resume bullets |
| **Total** | **25 Nov – 24 Dec** | **~56–65** | Excludes the 18–21 Dec model build, which has no hour estimate yet |

The total is a little higher than the previous version's ~62–71 hours, because the build days run 5–6 hours each instead of ~3–5 around classes. The exam weeks get lighter, because nothing is left to build by then. *After the 4 Dec reschedule the total is ~56–65 h: Stage 4 core shrinks from ~15–18 h to ~6 h by cutting Grafana and the Thu 3 Dec preview, and the post-launch block shrinks to Tue 8 Dec.*

### Build days — Thu 26 Nov to Sun 6 Dec (~45–54 hours planned; Wed 2 – Fri 4 Dec lost)

| Date | Classes (ET) | Hours | Work |
| --- | --- | ---: | --- |
| Wed 25 Nov | done | ~7 | **Stages 0 and 1 done.** Recorder running on grokbot and the Mac; scaffold, `docker-compose.yml` (Redis and TimescaleDB), `grt-fetch` CLI, 11 tests. |
| Thu 26 Nov | COMMST223 8:30–10:20; CS135 2:30–3:50 | 5–6 | **Stage 2 starts.** Pin the contracts: Timescale migrations (hypertables, versioned static tables, idempotency keys) and Redis message shapes for `grt.vp`, `grt.tu`, `grt.alerts`, `grt.static`. Copy grokbot's archive to the Mac. Start the poller. |
| Fri 27 Nov | MATH137 9:30–10:20; MATH135 12:30–1:20 | 5–6 | Finish the poller (archive → parse → Redis Streams with consumer groups). Daily static refresh into versioned tables. Start the realized-arrival spike on recorded data. |
| Sat 28 Nov | — | 5–6 | Processor: join to the static version in effect, compute delay = predicted − scheduled (America/Toronto), idempotent upserts. Close the realized-arrival spike and promote the rule. |
| Sun 29 Nov | — | 5–6 | Backfill from 25 Nov; a SQL query returns delays for a UW stop; expiry alert job scheduled. **Close Stage 2** (~2–3 h). **Stage 3 starts:** unit tests (~3 h). *Actual: nothing was committed on Sun 29 Nov; this work moved to Mon 30 Nov.* |
| Mon 30 Nov | MATH137 9:30–10:20; MATH135 12:30–1:20 | 5–6 | Hypothesis property tests and replay tests from recorded fixtures; GitHub Actions gating `main`; stale-feed, static-expiry, and recorder-heartbeat alerts page a webhook; CI gate proof. **Close Stage 3.** *Actual: Stage 2 closed (backfill 25–30 Nov, expiry job, UW query) and Stage 3 closed the same day; live webhook paging waits on a webhook URL. Stage 4 keeps Tue 1 – Thu 3 Dec; Fri 4 Dec build and Sat 5 Dec launch are unchanged.* |
| Tue 1 Dec | COMMST223 8:30–10:20; CS135 2:30–3:50 | 5–6 | **Stage 4.** Pin the API models; FastAPI `/vehicles`, `/stop/{id}`, `/health` with contract tests. *Actual: no Stage 4 work; the backfill was re-run on the merged grokbot archive. Moved to Sat 5 Dec.* |
| Wed 2 Dec | MATH137 9:30–10:20; MATH135 12:30–1:20 | 5–6 | Stage 4: React + MapLibre live map and stop page against the API. *Actual: no GRT work. Moved to Sat 5 Dec.* |
| Thu 3 Dec | COMMST223 8:30–10:20; CS135 2:30–3:50 | 5–6 | Stage 4: Prometheus metrics (ingest/write lag, throughput, archive age) and a Grafana skeleton; local end-to-end. Share a tunnel URL with one or two classmates for a first look. **Close Stage 4 core.** *Actual: no GRT work. API and map moved to Sat 5 Dec; Grafana cut to a minimal panel or deferred; the preview is optional.* |
| Fri 4 Dec | MATH137 9:30–10:20; MATH135 12:30–1:20 | 5–6 | **Stage 5a:** deploy to the chosen host with TLS and daily backups. **Stage 5d:** the UW "Is my bus late?" page with presets, the unofficial-project disclaimer, and attribution. **Build done.** *Actual: no GRT work; rescheduled the same day. Moved to Sun 6 Dec.* |
| Sat 5 Dec | — | ~6 | **Stage 4 core.** Pin the API models; FastAPI `/vehicles`, `/stop/{id}`, `/health` with contract tests; React + MapLibre live map against the API; local end-to-end. **Close Stage 4 core.** |
| Sun 6 Dec | — | ~6 | **Stage 5a:** deploy (*Actual: public host = Aaron's MacBook behind a free Cloudflare quick tunnel, up only while awake; the Linux box stack = backup recorder (its network blocks tunnels); no VPS*): recorder, ingest, processor, API, expiry alert, TLS, daily backups, `GRT_ALERT_WEBHOOK` set. **Stage 5d:** the UW "Is my bus late?" page with presets, the unofficial-project disclaimer, and attribution. Grafana: a minimal freshness/expiry panel, or deferred. **Build done.** |

**By Sunday 6 December (was Friday 4 December), everything you build is done:** Stages 1–4, deploy, and the UW page. Still to come are things that need time to pass: launch traffic, more recorded data, the next bus schedule (due before 25 April 2027), and measured numbers.

### Launch — Mon 7 Dec (~3–4 hours; was Sat 5 Dec)

- Public launch: the UW page plus an X/README post, the day before classes end.
- **Baseline v0 (Stage 5b):** a mean-delay baseline on the labels recorded so far (about 12 days), with a time-held-out split. The model card is marked *preliminary* and states its sample size. Don't put its numbers on the resume yet.

### After launch — Tue 8 Dec (~1 hour; was Sun 6 – Tue 8 Dec)

Fix bugs that launch users report, check recorder health. No new features.

### Exams, early — Wed 9 Dec to Sun 13 Dec (~2 hours, light)

- Recorder health (the Stage 5a host's heartbeat and archive growth; grokbot and the Mac are backups) at least once a day. Never cut this.
- Fix any red CI.
- No model work in this block. Deploy fixes and the expiry alert come first.
- Check that the static refresh is loading new zips. The current bus window ends 25 April 2027, so the 7-day expiry warning fires about 18 April 2027.

### Exams — Mon 14 Dec to Thu 17 Dec (~2–3 hours, light)

Aaron's last final is MATH135 on Thu 17 Dec. The official exam period continues through 23 December, and 20 December is an official emergency exam day. It is no longer the bus-schedule end date, and the current bus zips run to 25 April 2027.

- **Static schedule (never cut):** if GRT publishes the next bus zip in this block, confirm it loads and joins (trip_id overlap, UW preset stop names), and keep versioned snapshots. If it hasn't appeared, nothing is due yet: the expiry alert fires about 18 April 2027. Treat a missing refresh as a failure, not a silent break.
- Grafana and docs polish only. No model work yet.

**Deliverable:** any new bus zip loaded, and the expiry alert still live.

### Model build — Fri 18 Dec to Mon 21 Dec (Stage 5c; hours not yet estimated)

Starts the day after the last final. The static refresh and the expiry alert still come first. If either is broken, fix it before doing model work.

- **Walk-forward evaluation harness** (`feat/s5c-1-walkforward-eval`): a frozen time-based split and vehicle-observed `STOPPED_AT` labels.
- **Matched lead-time scoring:** the historical baseline, GRT, and the tree are scored on the same arrivals at the same lead time, using only information available by the cutoff. Coverage is reported.
- **Schedule and live-feed features:** route, stop, time of day, day of week, and recent trip delay available at prediction time.

**Deliverable:** the harness scores the baseline and GRT on held-out arrivals, and the feature table is ready for training on 23 Dec.

### Wrap-up — Tue 22 Dec to Thu 24 Dec (~4–6 hours)

The official exam period runs through 23 December. 22 December is Aaron's 18th birthday, so that day is a recorder check only. The project ends 24 December. Before then, confirm the static refresh and the expiry alert (with its webhook) will keep running over the break: the bus window ends 25 April 2027, and the alert fires about 18 April 2027.

- **Wed 23 Dec: train the tree and run the head-to-head.** Fit the tree and historical baseline on earlier days and compare both against GRT on the same held-out arrivals, starting with ION 301 at University of Waterloo Station. Give this work priority over optional features and demo polish.
- **Thu 24 Dec: model card and wrap-up.** Write the model card and freeze its numbers, together with the demo, README metrics, and resume bullets. Label the model result **preliminary** and state its sample size, coverage, and train and test dates. The January re-evaluation below is already planned.

**Deliverable:** a stable public URL, measured README metrics, a reproducible tree evaluation, and a model card. Finalize the model resume bullet once the held-out comparison supports its wording.

### January in-term re-evaluation — from Mon 11 Jan 2027 (planned; after the 24 Dec project end)

Planned, not a fallback. Winter lectures resume Mon 11 Jan 2027, when in-term service and riders return.

- Before then: the recorder and pipeline must keep running. The current bus zips run through 25 April 2027, so January is covered; the expiry alert and static refresh must keep running for the zip after that.
- Re-run the frozen Stage 5c harness, with the same lead time and the same three predictors, on held-out in-term January weekdays. Train only on days before the test window.
- Update the model card: replace the preliminary December figures, and keep the December and holiday results as separate, labelled slices.
- Update the model resume bullet only from this result.

---

## 10. Metrics for resume bullets (placeholders only)

Fill these from Grafana and the model card during the 24 December wrap-up. Model figures from 24 December are preliminary. Replace them with the January in-term re-evaluation once it runs. Use “cutting arrival-time error by [Z%]” only if the matched held-out comparison shows a reduction.

- Entities ingested per day, and peak entities per second, by feed
- p50 / p99 ingest lag and write lag (ms)
- Data-quality: time-to-detect a stale feed in the replay test, and (if it happens live) a real incident; static refreshes picked up automatically (30 November; the next due before 25 April 2027)
- Model: MAE in seconds for the tree, historical baseline, and GRT on the same held-out arrivals. Record the train and test periods, lead time, sample sizes, and percentage change relative to GRT.
- Reliability: successful-poll rate over a named period (ideally 25 November–24 December)
- Users (only if you actually measure them): unique campus-page visitors or watched stops, with dates (expect a small holiday count; the January re-post is when this may move)

**Bullet template (no invented numbers):**

> Built a real-time Grand River Transit / ION ingest pipeline (GTFS-rt → Redis Streams → TimescaleDB) processing \[N entities/day\] with \[p99\] ms ingest lag; added feed-staleness and missing-vehicle alerts (replay-tested, pages within \[T\] s); trained a delay model with \[MAE\] s MAE on a time-held-out week, \[beating / trailing\] a route-stop-tod baseline by \[Δ\] s and GRT's own GTFS-rt prediction by \[Δ\] s.

Optional second bullet:

> Shipped an unofficial "Is my bus late?" page for UW stops (React + FastAPI) used by \[U\] people after launch, with a public Grafana dashboard for throughput and p50/p99 lag.

---

## 11. Getting real users

A UW-student launch over the holidays will get less traffic than a term-time launch. Plan two waves:

1. **Preview on Sat 5 or Sun 6 December, if time allows:** share a tunnel URL with one or two classmates. Collect the first bug reports.
2. **Public "Is my bus late?" page and X post on Mon 7 December,** with the unofficial-project disclaimer, while classes are still on (they end 8 December). This is the main chance at real term-time users before the break.
3. **Re-post when Winter term starts on 11 January 2027,** when students are riding GRT again. That post is how the user-count bullet can become real; it is marketing, not new scope, and can happen after the 24 December engineering deadline.

Product notes:

- Default landing page: type a stop or pick a UW preset ("UW / DC", "University / Seagram ION", "St. Jacobs / University", "UW Place / Columbia" — verify stop names against the static feed at build time, and again after each bus schedule change).
- Answer one question in one screen: *is my next bus/ION late, by how much, and how confident is that?*
- Optional later: a "text me if 19 is >5 min late" alert once quality is stable (stretch).
- Do not scrape EasyGO or imply GRT partnership. Licence forbids implying endorsement.

---

## 12. Stretch goals (only if a block finishes early, or after the 24 December launch)

- GBFS shared-mobility feed is listed on GRT open data at https://mds-global-kcw.neuron-mobility.com/gbfs/2 — **not verified live** (TLS error when fetched on 25 Nov 2026). Re-check before building on it.
- Compare campus vs ION delay distributions in a short public notebook.
- CI eval gate: fail the build if MAE on the frozen split regresses beyond a set margin.
- Retention/compression write-up (Timescale chunk size, disk before/after) for a "database internals" talking point.
- Cheap uptime monitor (Healthchecks.io or similar) so a dead poller pages you during exams — strongly recommended, even though listed here, because the 9–23 December exam blocks will be hands-off.
- A public `/metrics` or read-only Grafana to back resume numbers if a recruiter asks.

---

## 13. Verification log

All GRT and weather fetches in §1 were live HTTP 200 responses on 25 November 2026, about 1:58–2:00 PM America/Toronto, from an unauthenticated client. Protobuf entity counts were parsed with `gtfs-realtime-bindings`. Static row counts come from the unzipped zips fetched the same afternoon. The bus static end date of 20 December 2026 is from that sample. Both recorders fetched the next bus window on 30 November 2026 (service 30 November 2026 – 3 January 2027); the recorder then captured zips on 12 and 14 December 2026 that run through 25 April 2027. The publish date of the window after that is unverified.

Aaron's last final (MATH135, Thu 17 December) comes from Aaron on 6 December. UW Fall 2026 academic dates were checked on 25 November 2026 against official Important Dates pages: classes end 8 December 2026; pre-examination study day 9 December 2026 (https://uwaterloo.ca/important-dates/undergraduate/2026-2027/pre-examination-study-days); final examination period 10–23 December 2026 including emergency days (https://uwaterloo.ca/important-dates/undergraduate/2026-2027/final-examination-period); holiday closure 24–31 December 2026 (https://uwaterloo.ca/important-dates/undergraduate). Aaron's other exam sittings were not looked up.

This file was rewritten on the evening of 25 November 2026 to compress the end date from 31 December 2026 to 24 December 2026 and to front-load Stages 1–4 before classes end on 8 December. Academic dates above were not re-fetched for this rewrite. Later the same evening, the build was tightened to finish Fri 4 December (about 5–6 h/day) with launch on Sat 5 December, and Aaron confirmed that grokbot runs the primary recorder 24/7. Stage 0 being done, and the recorder running 24/7 on the box at `/workspace/grt-archive` with the Mac as backup, reflects the state of the project that evening. *Correction (Tue 15 Dec): neither recorder has actually run 24/7. Both hosts sleep (the Stage 0 note near the top lists grokbot's gaps). The Mac's raw archive manifest has a snapshot in 55.3% of 30-second slots from 25 Nov 2026 2:56 PM ET to 15 Dec 2026 (38.0% in the week of 30 Nov – 6 Dec, 66.6% in the week of 7–13 Dec).* On Fri 4 December the build days were rescheduled after a two-day slip (no GRT work after Tue 1 December): build done Sun 6 December, launch Mon 7 December, Grafana cut to a minimal panel or deferred; 8–24 December unchanged.

Unverified or qualified:

- 30-second RT cycle is **observed** from one poll window, not a written GRT SLA.
- Mid-afternoon entity counts are not daily totals and not peak-hour totals.
- No public historical GTFS-rt archive was found; one may exist behind a Transitland subscription or another vendor — not confirmed.
- GBFS URL was not successfully fetched.
- Climate-hourly lag (newest row ~15 hours behind at fetch time) may change; re-check during the build.
- SWOB / NAV CANADA licensing and freshness were not fully cleared.
- Region licence page heading vs "version 1.0" body wording is inconsistent; follow the official page.
- GRT holiday service levels in late December were not verified.
- Winter 2027 lectures starting Mon 11 January 2027 is taken from the project brief and Aaron's 6 December review, not re-fetched from UW.
