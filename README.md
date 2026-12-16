# GRT / ION real-time delay pipeline

[![ci](https://github.com/defAaron/grt/actions/workflows/ci.yml/badge.svg)](https://github.com/defAaron/grt/actions/workflows/ci.yml)

An unofficial student project. It is not affiliated with Grand River Transit or the Region of Waterloo.

GRT's live GTFS-realtime feed gives predicted arrival times but doesn't say how late a bus is. It also gives no warning when the feed goes stale. This project:

1. records the live feed every ~30 s into an immutable raw archive
2. joins it to the static schedule to compute real delays
3. raises alerts when the data looks wrong (stale feed, missing vehicles, schedule about to expire)
4. benchmarks a gradient-boosted delay model and a historical baseline against GRT's live ETAs
5. serves an "Is my bus late?" page for UW students

**Status:** Stage 0 is live: the raw recorder has been recording since 25 Nov 2026 on a laptop host, so there are gaps when it sleeps (see [recorder/README.md](recorder/README.md)). Measured as the share of 30-second slots with a recorded snapshot in the Mac's raw archive manifest, from 25 Nov 2026 2:56 PM ET to 15 Dec 2026, it recorded 55.3% of slots overall, 38.0% in the week of 30 Nov – 6 Dec and 66.6% in the week of 7–13 Dec. Stage 1 is done: the repo scaffold, the compose file for Redis and TimescaleDB, and the `grt-fetch` CLI. Stage 2 (ingest core: processor, backfill from 25 Nov, static expiry alert) and Stage 3 (tests, CI gating `main`, watchdog) closed on 30 Nov. Stage 4's core (API and live map) closed on 5 Dec. On 15 Dec, per-snapshot ingest timings (`grt-latency`) and localhost Prometheus + Grafana were added; neither has published figures yet. The bus schedule in use (zips captured 12 and 14 Dec) runs through 25 Apr 2027, so the 7-day expiry alert fires about 18 Apr 2027.

## Try it

The "Is my bus late?" page for UW (ION 301 at UW Station and the campus bus stops) is at **`<URL>`**. Add `/map` to the URL for the live map.

- The link is a Cloudflare quick-tunnel URL (`https://<words>.trycloudflare.com`). **It changes every time the tunnel restarts**, so an old link can stop working. The current one is posted here and on the launch post.
- The site runs on Aaron's Mac and **is only up while the Mac is awake**. If the page doesn't load, the Mac is probably asleep. The raw feed keeps being recorded on a backup machine either way.
- This is an unofficial student project, not affiliated with or endorsed by Grand River Transit or the Region of Waterloo. Delays are estimates computed from GRT's public GTFS feeds, so check official sources before you travel.

Launch steps: [docs/launch.md](docs/launch.md).

## Develop

Install [uv](https://docs.astral.sh/uv/) to run the CLI and tests. Docker is optional for Stage 1.

```bash
uv sync --locked                 # create .venv with runtime + dev dependencies
uv run grt-fetch --help          # offline installation check
uv run grt-fetch                 # fetch every feed once, write raw files to ./data/fetch, print counts
uv run grt-fetch --skip-static --json
uv run pytest                    # offline tests
uv run ruff check .

# Optional local services
cp .env.example .env             # then change POSTGRES_PASSWORD
docker compose up -d             # Redis 7.4 + TimescaleDB 2.17 (pg16), bound to localhost only
```

`grt-fetch` is for ad-hoc checks. The raw archive comes from the recorder, not from this CLI.

## Docs

| Doc | What's in it |
| --- | --- |
| [docs/plan.md](docs/plan.md) | Full build plan for 25 Nov to 24 Dec 2026 (source of truth) |
| [docs/stages.md](docs/stages.md) | Build stages, deliverables, and which stages use the orchestration and branch tags |
| [docs/architecture.md](docs/architecture.md) | Components, data flow, storage |
| [docs/deploy.md](docs/deploy.md) | Stage 5a runbook: the Mac as public host (awake-only) behind a Cloudflare Tunnel, the Linux box as backup recorder, restart, backups, verification, rollback |
| [docs/data-sources.md](docs/data-sources.md) | Feed URLs, update cadence, schema notes, licences |
| [docs/orchestration.md](docs/orchestration.md) | Definition of the orchestration tag (subagent delegation rules) |
| [docs/branching.md](docs/branching.md) | Definition of the branch tag (parallel branches, spikes, merge gates) |
| [docs/commits.md](docs/commits.md) | Staggered commit convention |

## Monitoring

Self-hosted Prometheus and Grafana (free OSS images, no accounts) chart feed freshness, throughput, arrival predictions, p50/p99 stream-to-commit latency, Redis stream lag, errors and uptime. Both run **on localhost only**: Grafana at http://127.0.0.1:3000 and Prometheus at http://127.0.0.1:9090. They are never exposed through the proxy or the public tunnel, and the workers' `/metrics` ports aren't published. On the Mac, after pulling:

```sh
cd ~/grt-deploy && git pull --ff-only
ops/init-env.sh   # adds a generated GRT_GRAFANA_ADMIN_PASSWORD to .env
ops/box-up.sh     # starts prometheus + grafana (compose profile "monitoring")
curl -fsS http://127.0.0.1:9090/-/ready && open http://127.0.0.1:3000
```

Uptime is measured against wall-clock time. It is the share of 1-minute buckets in the selected range that have their own sample showing fresh data, so minutes when the Mac was asleep and nothing was recorded count as down rather than being skipped. Definitions, the exact queries and the metric list: [docs/deploy.md §12](docs/deploy.md#12-monitoring-prometheus--grafana-localhost-only).

Grafana's latency percentiles are interpolated within histogram buckets. Latency figures to quote come from the read-only `grt-latency` report over `ingest_timings`. On the Mac it runs inside the processor container, since TimescaleDB has no host port:

```sh
docker compose -f docker-compose.prod.yml exec processor /app/.venv/bin/python -m quality.ingest_latency --since <date> --until <date>
```

Where the libpq variables (`PGHOST`, `PGUSER`, …) reach the database, `uv run grt-latency --since <date> --until <date>` does the same. Before it reports anything, migration `0005_ingest_timings.sql` must be applied ([docs/deploy.md](docs/deploy.md)). Stage definitions and clock caveats: [docs/contracts.md](docs/contracts.md#ingest-latency).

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
