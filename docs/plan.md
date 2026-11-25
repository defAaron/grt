# GRT / ION real-time transit pipeline — 25 Nov–24 Dec 2026 build plan

## Timeline change (Nov 25, 2026)

The timeline was compressed to finish by **24 December 2026**, not 31 December. Work is front-loaded: about 20–25 hours per week from 25 November through 8 December, so Stages 1–4 (scaffold and fetch CLI, ingest core, tests/CI, API, and the live map) land before finals. 9–23 December stays light (polish, tests, docs, README, the dashboard, and the 20 December static refresh). Wrap-up is 23–24 December: a demo, README metrics measured from real data, and resume-bullet finalization. The gradient-boosted model remains a stretch goal because the dataset will still be small (at most about four weeks).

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

**Window: start today, Wednesday 25 November 2026; finish by Thursday 24 December 2026.** This is about four weeks, not a Winter-term project and not a run through 31 December. Winter lectures start 11 January 2027 and are out of scope except for a launch re-post.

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

Hour budget is front-loaded: **about 20–25 hours per week from 25 November through 8 December** while classes are still on and there is free time, **light during study day and exams (9–23 December)**, and a **wrap-up on 23–24 December**. Campus is closed 24–31 December; the project ends on the 24th, with no 25–31 December work block.

---

## Critical path: keep recording, then backfill

There is **no public full-resolution historical GRT GTFS-rt archive**. The delay model, replay tests, and held-out evaluation all depend on raw snapshots you collect yourself.

**Stage 0 is done (25 November 2026, afternoon).** The recorder writes immutable `.pb.gz` files on a 15-second cycle and must stay up 24/7. The primary archive is on the always-on box at `/workspace/grt-archive` (restart loop included). Aaron's Mac LaunchAgent `local.grt.recorder` is the backup. Do not stop either. If the box heartbeat in `heartbeat.json` is more than two minutes old, restart the recorder before any feature work.

When the join/realized-arrival logic lands in Week 1 (see §9), **replay this archive** to backfill labels from 25 November onward. Copy `/workspace/grt-archive` to the Mac or the eventual host **before that backfill**, so the processor sees the full box archive, not only the Mac backup. If the recorder had only started when the processor was finished, you would have thrown away the first week.

The bus static GTFS in the 25 November sample only covers service through **20 December 2026**. A daily auto-refresh (and an expiry alert) must be in place before that date — it is scheduled in Week 1 with the ingest core, and the cutover is confirmed in the 14–20 December block. If it is missing, joins will break when GRT publishes the next schedule window. See §1.2.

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

The bus static window is short (~four weeks) and, in the 25 November sample, **ends 20 December 2026**. Refresh static feeds at least daily from the first week the processor exists. Alert when the maximum `calendar_dates` date is within 7 days (that alert should fire around 13 December). Before 20 December, confirm the next bus zip actually loads; keep versioned static snapshots so historical facts stay joined to the schedule that was in effect that day. Trip IDs will change across a cutover — do not join new realtime entities to an expired feed. Whether GRT will publish the next window before 20 December is unverified; treat a missing refresh as a page-worthy alert, not a silent failure. Timezone in `agency.txt`: `America/Toronto`.

### 1.3 Licence (GRT / Region data)

Covered by the **Region of Waterloo Open Data Licence** as published at the policy page above (the page heading says v.2.0; the "About this Licence" section on the same page also says "This is version 1.0" — use the official page, not a third-party summary).

You may copy, adapt, and use the data commercially. Attribution is **not required**; if you choose to credit, the specified text is: `Contains information provided by the Regional Municipality of Waterloo under licence`. You must not imply official endorsement, misrepresent the data or its source, or use Region logos/trademarks. Data is licensed "as is." Put a short disclaimer on the public site: this is an unofficial student project, not affiliated with GRT or the Region.

### 1.4 Historical data

- **Static GTFS versions:** Mobility Database archives daily snapshots (bus feed mdb-3150, ION feed mdb-3151: https://mobilitydatabase.org/). Transitland also archives static versions (`f-dpwz-grandrivertransit~bus`, `f-dpwz-grandrivertransit~lrt`: https://www.transit.land/). Useful if you need older schedules, including the post-20 December bus window once it appears.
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
         watchdog + alerts        (live + predict)     (baseline; GBT stretch)
                 |                    |
                 v                    v
         Prometheus / Grafana    React map + "Is my bus late?" UW page
```

Five jobs, one box (Docker Compose):

1. **Poller** — fetch the five RT endpoints on the observed cycle; fetch static daily. Persist the raw protobuf/zip *before* parsing (replay + training). Publish parsed messages to Redis Streams (`grt.vp`, `grt.tu`, `grt.alerts`, `grt.static`).
2. **Queue** — Redis Streams with consumer groups, so a crashed processor resumes without double-counting after an idempotent upsert.
3. **Stream processor** — join RT to the loaded static tables; write vehicle pings and per-stop arrival facts into Timescale hypertables; emit realized arrivals when a vehicle is `STOPPED_AT` a stop or when a stop falls off the remaining trip-update list and the last predicted time has stabilized (document the rule and test it on recorded feeds). Replay the raw archive to backfill from 25 November.
4. **Storage + model** — Timescale for time-series; ordinary Postgres tables for static GTFS (versioned by fetch date) and model metadata. A batch job trains/evaluates a baseline on realized arrivals with a time-held-out split. A gradient-boosted model is stretch; see §7.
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
| Deploy | Docker Compose on a small VPS (Hetzner/OVH) or Fly.io/Railway | One compose file for local and prod. A small VPS is usually cheaper once Timescale + Redis + Grafana are running; pick one host during the 23–24 December wrap-up and measure cost. |

Out of scope for v1 (see stretch): Kafka, Kubernetes, a public trip planner, native mobile.

---

## 4. Data-quality checks and alerts

Wire the stale-feed and static-expiry rules as soon as the processor exists (Week 1), and have them paging before classes end on 8 December. Page a webhook (Discord/Slack/email). Log every alert with the feed header timestamp.

- **Stale feed:** `now - header.timestamp` above 90 seconds (tune after you re-measure the cycle).
- **Missing vehicles:** bus or ION vehicle count drops below a *learned* time-of-day baseline (for example, a 14-day median minus a robust gap). Do not hard-code 156 or 10 — those were one mid-afternoon snapshot. Early in the archive, use a wider tolerance until you have enough days.
- **Empty or shrinking trip updates** during scheduled service hours.
- **Parse / schema errors:** protobuf fails to parse, required fields missing (`arrival.time`, `trip_id`, position). Alerts feed version staying at `0.1` is informational, not necessarily an error.
- **Static drift / expiry (hard date: 20 December 2026):** RT `trip_id`s not in the loaded static feed; max bus `calendar_dates` date within 7 days; static fetch hash unchanged when a new window was expected, or the fetch fails. Auto-refresh must succeed before the current window ends.
- **Clock skew:** feed header more than a few seconds in the future.
- **Processor lag:** Redis Stream lag (pending entries) above a threshold you measure once the pipeline is up.
- **Idempotency:** upserts keyed by `(feed_type, header_timestamp, entity_id)` so a retry does not double-count.
- **Recorder down:** a heartbeat or Healthchecks-style ping if the `.pb` archive has not grown for a few cycles — this matters most during exams, when you will not be watching the box.

---

## 5. Testing and CI

Tests gate merge on `main` in GitHub Actions. A failing replay or property test fails the build. Land the core suites in Week 2 (2–4 December), using fixtures already recorded, and only fix or extend them during the light exam window.

- **Unit:** protobuf parse, static load, delay join (`predicted_or_realized_unix − scheduled_unix`), stop matching, static version cutover.
- **Property-based (Hypothesis):** delay identity; join keys are unique per snapshot; upserts are idempotent; a later header timestamp never silently overwrites a raw archive file; time-zone conversion America/Toronto ↔ Unix is reversible for civil times in the feed.
- **Replay tests:** commit a fixture pack of recorded `.pb` files (include the 25 Nov 2026 samples plus later days). A test replays them through the processor and asserts row counts, a few known trip delays, and that quality rules fire on a deliberately stale/empty fixture and on a static feed past its `calendar_dates` end. This is the closest equivalent to Dylan's "pipeline triage that raises the pass rate."
- **Contract tests:** API schema for `/stop/{id}`, `/vehicles`, `/health`.
- **Model eval test (if a model ships):** a frozen eval split and a maximum MAE ceiling, updated only when you intentionally change the model. Prevents silent regressions.

---

## 6. Observability (numbers you will publish)

Instrument the poller and processor. A Grafana skeleton should be up by 8 December, polished during exams, and stay up in production.

Must-have metrics (histograms + counters):

- `ingest_lag_seconds` — poll completion minus `header.timestamp`, p50/p99
- `write_lag_seconds` — Timescale commit minus `header.timestamp`, p50/p99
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
- **Split:** by time, never random rows. Example: train on earlier recorded days, test on a later window that still includes in-term weekdays if you have them. Do not use only holiday dates (from 24 December onward) as the test set — holiday service would inflate or hide errors. Walk-forward if the label count allows it.
- **v1 goal — baseline:** mean delay for (`route_id`, `stop_id`, time-of-day bucket, weekday/weekend), computed only on the training window. Also report GRT's GTFS-rt prediction as a second baseline. Shipping pipeline metrics plus this MAE comparison is enough for a credible internship bullet.
- **Stretch — gradient-boosted model:** LightGBM or `sklearn.GradientBoostingRegressor`, with features such as route, stop, scheduled headway, time of day, day of week, recent delay of the same trip and of the previous vehicle on the same route, bus vs ION, and ECCC weather. **Only do this if the baseline already has enough clean labels to walk forward and the GBT beats both the mean baseline and (ideally) GRT's own feed on the held-out window.** If it does not, or if you have only a couple of weeks of clean labels after backfill, skip it and say so in the model card. You can keep recording into January and revisit the GBT after Winter term starts; that is post-deadline work, not required for 24 December.
- **Metric:** MAE in seconds, overall and sliced by route (especially ION 301 and UW campus buses 9, 13, 19, 30, 31, 201, 202 — *route usefulness for UW is a product choice, not a measured ridership claim*). Also report median AE and a late/early confusion table at a 3- and 5-minute threshold. State the train/test dates and the number of realized arrivals in the card.
- **Ship:** a versioned artifact (baseline, and GBT only if it earned it), a one-page model card (train window, sample size, MAE vs both baselines, known failure modes including holiday skew), and an API field next to `grt_predicted_delay_seconds`.

---

## 8. Deployment

- Local and prod share the same `docker-compose.yml` (poller, processor, Redis, Timescale, API, Prometheus, Grafana, optional frontend).
- Production: one small VPS or a Fly.io/Railway project, region close to Ontario, HTTPS, secrets in the host env, daily disk backups of the raw `.pb` archive and the database. Land this in the 23–24 December wrap-up, **by 24 December**.
- Retention: keep raw feeds for the whole collection window (they are small: on the order of a mid-afternoon ~280 KB of RT payloads every 30 seconds, which will be lower overnight — *measure actual daily disk*). Compress Timescale chunks older than 14 days; keep rollups.
- Public site: unofficial-project disclaimer, Region and ECCC attribution as required, no GRT/Region logos.
- Health: `/health` checks last successful poll age and DB connectivity; that is also a quality alert source.

---

## 9. Front-loaded milestones (25 November – 24 December 2026)

Same scope as the previous 25 November–31 December plan, compressed to finish on **24 December 2026**. Hours are estimates, not a quota. The heavy building happens now, while classes are still on and you have time: about 20–25 hours per week from 25 November through 8 December. Study day and finals (9–23 December) stay light. Wrap-up is 23–24 December. If a block slips, cut polish first, then the GBT; never cut the recorder or the 20 December static refresh.

| Window | Dates | Hours | What ships |
| --- | --- | ---: | --- |
| Week 1 | Wed 25 Nov – Tue 1 Dec | ~24–26 | Stage 1 (scaffold + fetch CLI) and Stage 2 (ingest, delay join, storage, backfill, static refresh job) |
| Week 2 | Wed 2 Dec – Tue 8 Dec | ~23–25 | Stage 3 (tests, CI, watchdog) and Stage 4 core (API, live map, Grafana skeleton) |
| Exams, early | Wed 9 Dec – Sun 13 Dec | ~3–4 | Polish, test fixes, README draft; 7-day expiry warning live |
| Exams + cutover | Mon 14 Dec – Sun 20 Dec | ~4–6 | Dashboard and docs polish; **static cutover before 20 Dec**; soft-launch if not already shared |
| Wrap-up | Mon 21 Dec – Thu 24 Dec | ~8–10 | Demo, README metrics from real data, resume-bullet finalization; deploy and baseline if time |
| **Total** | **25 Nov – 24 Dec** | **~62–71** | |

That total is higher than the previous plan's ~46–56 hours because the class weeks are now ~20–25 hours each instead of a light 10–12. Finals stay lighter than before. There is no 25–31 December work block.

Day-by-day detail runs through 8 December, while classes are on. After that, the work is listed at week-block level.

### Week 1 — Wed 25 Nov to Tue 1 Dec (~24–26 hours)

Classes as usual. Prefer evenings and the weekend; weekday mornings are for lectures.

| Date | Classes (ET) | Hours | Work |
| --- | --- | ---: | --- |
| Wed 25 Nov (evening) | MATH137 and MATH135 already done today | 3 | **Stage 1 starts.** The recorder is already running — only check the box heartbeat, then scaffold the repo (layout, `docker-compose.yml`, Python project config) and start the fetch CLI. |
| Thu 26 Nov | COMMST223 8:30–10:20; CS135 2:30–3:50 | 4 | Finish Stage 1: fetch CLI for all five RT feeds and both static zips, write raw files, print entity counts. Close Stage 1. If time remains, start the Redis Streams publisher. |
| Fri 27 Nov | MATH137 9:30–10:20; MATH135 12:30–1:20 | 3 | Pin Stage 2 contracts before fan-out: Timescale schema (hypertables, versioned static tables, idempotency keys) and Redis message shapes for `grt.vp`, `grt.tu`, `grt.alerts`, `grt.static`. |
| Sat 28 Nov | — | 4–5 | Stage 2: migrations, poller (archive → parse → Redis), daily static refresh job. |
| Sun 29 Nov | — | 4–5 | Stage 2: processor, delay = predicted − scheduled (America/Toronto), realized-arrival rule spike against the recorded archive. |
| Mon 30 Nov | MATH137 9:30–10:20; MATH135 12:30–1:20 | 3 | Copy the box archive to the Mac or host if that has not happened yet. Idempotent upserts; start replay backfill from 25 November. |
| Tue 1 Dec | COMMST223 8:30–10:20; CS135 2:30–3:50 | 3 | Finish Stage 2: backfill complete, a SQL query returns delays for a UW stop, expiry alert scheduled (max `calendar_dates` within 7 days). |

**Week 1 deliverable:** a 24/7 archive still growing, a fetch CLI, delay facts in Timescale backfilled from 25 November, and a scheduled static refresh job.

### Week 2 — Wed 2 Dec to Tue 8 Dec (~23–25 hours)

Last week of classes (lectures end Tuesday 8 December). Same pattern: evenings and the weekend.

| Date | Classes (ET) | Hours | Work |
| --- | --- | ---: | --- |
| Wed 2 Dec | MATH137 9:30–10:20; MATH135 12:30–1:20 | 3 | **Stage 3.** Unit tests for protobuf parse, static load, and the delay join; Hypothesis property tests (delay identity, unique join keys, idempotent upserts, no raw-archive overwrite). |
| Thu 3 Dec | COMMST223 8:30–10:20; CS135 2:30–3:50 | 3 | Stage 3: replay tests from recorded `.pb` fixtures (include 25 November samples); draft the GitHub Actions workflow. |
| Fri 4 Dec | MATH137 9:30–10:20; MATH135 12:30–1:20 | 3 | Close Stage 3: CI gates merge on `main`; stale-feed, static-expiry, and recorder-heartbeat alerts page a webhook. |
| Sat 5 Dec | — | 4–5 | **Stage 4.** FastAPI: `/vehicles`, `/stop/{id}`, `/health`. Contract tests for the API schema. |
| Sun 6 Dec | — | 4–5 | Stage 4: thin React + MapLibre live map against the API. |
| Mon 7 Dec | MATH137 9:30–10:20; MATH135 12:30–1:20 (last Monday lectures) | 3 | Stage 4: Prometheus metrics (ingest/write lag, throughput, archive age) and a Grafana skeleton; wire the map to the live API. |
| Tue 8 Dec | COMMST223 8:30–10:20; CS135 2:30–3:50 (classes end) | 3 | Close Stage 4 core: local end-to-end (map + API + live delays). Stub the README. Optional: share a localhost or tunnel URL with one classmate for a first look. |

**By Tuesday 8 December, the core is built:** Stage 1 (scaffold + fetch CLI), Stage 2 (ingest, delay computation, storage, backfill, static refresh), Stage 3 (tests, CI, watchdog), and Stage 4 core (API, live map, Grafana skeleton). The 20 December static cutover, dashboard polish, docs, deploy, and an honest baseline model remain for later blocks.

### Exams, early — Wed 9 Dec to Sun 13 Dec (~3–4 hours, light)

Pre-examination study day 9 December; exams start 10 December. No new product surface area. Short bursts only.

- Recorder health (box heartbeat + archive growth) at least once a day — never cut.
- Fix any red CI or flaky replay tests.
- Draft the README (architecture, how to run, disclaimer).
- Confirm the 7-day static-expiry warning is live by about 13 December (the current bus window ends 20 December).

**Deliverable:** green CI, a watchdog you trust, a README draft, and a still-growing archive.

### Exams + static cutover — Mon 14 Dec to Sun 20 Dec (~4–6 hours, light)

Exams continue through 23 December. **20 December is both the bus-schedule end date and an official emergency exam day** — do not plan an all-day coding session that date. Prefer a short evening check on or before the 19th, once you know your exam timetable.

- Polish the Grafana dashboard and docs. Do not start new features.
- **Static cutover (never cut):** confirm the next bus GTFS window loads before 20 December; keep versioned snapshots. If GRT has not published the next zip, the expiry alert must page you — treat a missing refresh as a failure, not a silent break.
- Soft-launch the live map to classmates still on campus for exams, if you did not already share it in Week 2. Holiday/exam traffic will be modest; that is expected.

**Deliverable:** a shareable live map, a Grafana view with real numbers (still placeholders on the resume until wrap-up), and a successful static refresh (or a loud alert if the next zip is missing).

### Wrap-up — Mon 21 Dec to Thu 24 Dec (~8–10 hours)

Official exam period still runs through 23 December. 22 December is Aaron's 18th birthday — keep that day to a recorder check only. 21 December is also light. Put the remaining hours on **23–24 December**. Campus is closed 24–31 December; **the project ends 24 December**, with no 25–31 December work block.

- Mon 21 Dec (~2 hours): recorder health, small fixes only.
- Tue 22 Dec: birthday. Recorder heartbeat check; nothing else planned.
- Wed 23–Thu 24 Dec (~6–8 hours): **wrap-up.** End-to-end demo (local or deployed). Deploy to the chosen host with TLS and backups if it is not already up. Polish the UW "Is my bus late?" page. Train the **baseline** on a time-held-out split of the recorded labels if you have enough; write the model card with sample size and MAE vs the mean baseline and vs GRT's feed. Attempt the GBT only if that evaluation justifies it (likely skip — you will have at most about four weeks of data). Public launch and a short X/README post **by 24 December**. **Freeze resume numbers from Grafana and the model card — measure them from real data, never invent them.** Finalize the forecast bullets by replacing every `[bracket]` with a measured figure, or drop the clause.

**Deliverable:** a demo, a README whose metrics are measured from real data, finalized resume bullets, and (if time) a stable public URL plus an honest model card. The pipeline, tests, alerts, and published lag/throughput numbers are the must-ships; the GBT is not.

---

## 10. Metrics for resume bullets (placeholders only)

Fill these from Grafana and the model card during the 23–24 December wrap-up. Leave a blank rather than guess. If the GBT was not shipped, drop that clause.

- Entities ingested per day, and peak entities per second, by feed
- p50 / p99 ingest lag and write lag (ms)
- Data-quality: time-to-detect a stale feed in the replay test, and (if it happens live) a real incident; static refresh on or before 20 December
- Model: MAE (seconds) on a named time-held-out window, vs mean baseline and vs GRT GTFS-rt; number of realized arrivals in train/test; mention if a GBT was not trained because of sample size
- Reliability: successful-poll rate over a named period (ideally 25 November–24 December)
- Users (only if you actually measure them): unique campus-page visitors or watched stops, with dates (expect a small holiday count; the January re-post is when this may move)

**Bullet template (no invented numbers):**

> Built a real-time Grand River Transit / ION ingest pipeline (GTFS-rt → Redis Streams → TimescaleDB) processing \[N entities/day\] with \[p99\] ms ingest lag; added feed-staleness and missing-vehicle alerts (replay-tested, pages within \[T\] s); trained a delay model with \[MAE\] s MAE on a time-held-out week, \[beating / trailing\] a route-stop-tod baseline by \[Δ\] s and GRT's own GTFS-rt prediction by \[Δ\] s.

Optional second bullet:

> Shipped an unofficial "Is my bus late?" page for UW stops (React + FastAPI) used by \[U\] people after launch, with a public Grafana dashboard for throughput and p50/p99 lag.

---

## 11. Getting real users

A UW-student launch over the holidays will get less traffic than a term-time launch. Plan two waves:

1. **Soft-launch once the map works (from 8 December, and again during exams):** share it with classmates who are still on campus. Collect first bug reports. Do not expect a large user count.
2. **Public "Is my bus late?" page and X post by 24 December,** with the unofficial-project disclaimer.
3. **Re-post when Winter term starts on 11 January 2027,** when students are riding GRT again. That post is how the user-count bullet can become real; it is marketing, not new scope, and can happen after the 24 December engineering deadline.

Product notes:

- Default landing page: type a stop or pick a UW preset ("UW / DC", "University / Seagram ION", "St. Jacobs / University", "UW Place / Columbia" — verify stop names against the static feed at build time, and again after the 20 December cutover).
- Answer one question in one screen: *is my next bus/ION late, by how much, and how confident is that?*
- Optional later: a "text me if 19 is >5 min late" alert once quality is stable (stretch).
- Do not scrape EasyGO or imply GRT partnership. Licence forbids implying endorsement.

---

## 12. Stretch goals (only if a block finishes early, or after the 24 December launch)

- Gradient-boosted delay model, and only with a time-held-out win over the baselines (see §7). Revisit after more January data if December is too thin.
- GBFS shared-mobility feed is listed on GRT open data at https://mds-global-kcw.neuron-mobility.com/gbfs/2 — **not verified live** (TLS error when fetched on 25 Nov 2026). Re-check before building on it.
- Compare campus vs ION delay distributions in a short public notebook.
- CI eval gate: fail the build if MAE on the frozen split regresses beyond a set margin.
- Retention/compression write-up (Timescale chunk size, disk before/after) for a "database internals" talking point.
- Cheap uptime monitor (Healthchecks.io or similar) so a dead poller pages you during exams — strongly recommended, even though listed here, because the 9–20 December exam blocks will be hands-off.
- A public `/metrics` or read-only Grafana to back resume numbers if a recruiter asks.

---

## 13. Verification log

All GRT and weather fetches in §1 were live HTTP 200 responses on 25 November 2026, about 1:58–2:00 PM America/Toronto, from an unauthenticated client. Protobuf entity counts were parsed with `gtfs-realtime-bindings`. Static row counts come from the unzipped zips fetched the same afternoon. The bus static end date of 20 December 2026 is from that sample; the publish date of the next window is unverified.

UW Fall 2026 academic dates were checked on 25 November 2026 against official Important Dates pages: classes end 8 December 2026; pre-examination study day 9 December 2026 (https://uwaterloo.ca/important-dates/undergraduate/2026-2027/pre-examination-study-days); final examination period 10–23 December 2026 including emergency days (https://uwaterloo.ca/important-dates/undergraduate/2026-2027/final-examination-period); holiday closure 24–31 December 2026 (https://uwaterloo.ca/important-dates/undergraduate). Aaron's individual exam sittings were not looked up.

This file was rewritten on the evening of 25 November 2026 to compress the end date from 31 December 2026 to 24 December 2026 and to front-load Stages 1–4 before classes end on 8 December. Academic dates above were not re-fetched for this rewrite. Stage 0 being done, and the recorder running 24/7 on the box at `/workspace/grt-archive` with the Mac as backup, reflects the state of the project that evening.

Unverified or qualified:

- 30-second RT cycle is **observed** from one poll window, not a written GRT SLA.
- Mid-afternoon entity counts are not daily totals and not peak-hour totals.
- No public historical GTFS-rt archive was found; one may exist behind a Transitland subscription or another vendor — not confirmed.
- GBFS URL was not successfully fetched.
- Climate-hourly lag (newest row ~15 hours behind at fetch time) may change; re-check during the build.
- SWOB / NAV CANADA licensing and freshness were not fully cleared.
- Region licence page heading vs "version 1.0" body wording is inconsistent; follow the official page.
- GRT holiday service levels in late December were not verified.
- Winter 2027 lectures starting 11 January 2027 is taken from the project brief and Aaron's earlier plan, not re-fetched for this rewrite.
