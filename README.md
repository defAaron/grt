# GRT / ION real-time delay pipeline

An unofficial student project. It is not affiliated with Grand River Transit or the Region of Waterloo.

GRT's live GTFS-realtime feed gives predicted arrival times but doesn't say how late a bus is. It also gives no warning when the feed goes stale. This project:

1. records the live feed every ~30 s into an immutable raw archive
2. joins it to the static schedule to compute real delays
3. raises alerts when the data looks wrong (stale feed, missing vehicles, schedule about to expire)
4. trains a delay model and compares it with GRT's own predictions
5. serves an "Is my bus late?" page for UW students

**Status:** Stage 0 is live. The raw recorder has run 24/7 since 25 Nov 2026 (see [recorder/README.md](recorder/README.md)). Stages 1+ are not built yet.

## Docs

| Doc | What's in it |
| --- | --- |
| [docs/plan.md](docs/plan.md) | Full build plan for 25 Nov to 31 Dec 2026 (source of truth) |
| [docs/stages.md](docs/stages.md) | Build stages, deliverables, and which stages use the orchestration and branch tags |
| [docs/architecture.md](docs/architecture.md) | Components, data flow, storage |
| [docs/data-sources.md](docs/data-sources.md) | Feed URLs, update cadence, schema notes, licences |
| [docs/orchestration.md](docs/orchestration.md) | Definition of the orchestration tag (subagent delegation rules) |
| [docs/branching.md](docs/branching.md) | Definition of the branch tag (parallel branches, spikes, merge gates) |
| [docs/commits.md](docs/commits.md) | Staggered commit convention |

## Live feeds (no API key)

| Feed | URL |
| --- | --- |
| Bus vehicle positions | https://webapps.regionofwaterloo.ca/api/grt-routes/api/vehiclepositions/1 |
| Bus trip updates | https://webapps.regionofwaterloo.ca/api/grt-routes/api/tripupdates/1 |
| ION vehicle positions | https://webapps.regionofwaterloo.ca/api/grt-routes/api/vehiclepositions/2 |
| ION trip updates | https://webapps.regionofwaterloo.ca/api/grt-routes/api/tripupdates/2 |
| Service alerts | https://webapps.regionofwaterloo.ca/api/grt-routes/api/alerts |
| Bus static GTFS | https://webapps.regionofwaterloo.ca/api/grt-routes/api/staticfeeds/1 |
| ION static GTFS | https://webapps.regionofwaterloo.ca/api/grt-routes/api/staticfeeds/2 |

## Planned stack

Python 3 + FastAPI · Redis Streams · Postgres 16 + TimescaleDB · React + MapLibre · pytest + Hypothesis · GitHub Actions · Prometheus + Grafana · Docker Compose

## Attribution

Contains information provided by the Regional Municipality of Waterloo under licence.
Data Source: Environment and Climate Change Canada.
