# Deploy runbook (Stage 5a): Aaron's Mac behind a Cloudflare Tunnel

Everything is free: no VPS, no card, no paid service, no sign-up for the default path.

| Host | Role | Runs |
| --- | --- | --- |
| **Aaron's MacBook** (macOS, Apple Silicon) | **Public host, awake-only** | The stack in Docker Desktop (no recorder container), a Cloudflare quick tunnel, and the backup loop. The archive `~/grt-archive` is written by the existing launchd agent `local.grt.recorder`. |
| **Aaron's Linux box** (`/workspace/code/grt-deploy`) | **Backup recorder** | The same stack *with* its own recorder writing `/workspace/grt-archive`. Its tunnel can't connect (§10), so it is not public. |

**Awake-only.** The site, the API and the Mac's recorder run only while the Mac is awake. **Closing the lid or letting the Mac sleep pauses everything**: the public URL goes down and the Mac archive has a gap for that time (the Linux box keeps recording). After every wake, run `ops/box-up.sh` (§3). The quick-tunnel URL changes every time cloudflared restarts, so re-share it after each restart, or set up a named tunnel (§5).

**How it runs on the Mac:** Docker Compose (`docker-compose.prod.yml`) in Docker Desktop with normal bridge networking. Only the proxy publishes a port, and only on `127.0.0.1:8080`; Redis, TimescaleDB and the API have no host ports. `cloudflared` runs on the Mac, connects *out* to Cloudflare, and forwards public HTTPS to the proxy. No inbound ports are opened. Caddy serves `/` = the UW "Is my bus late?" page, `/map` = the live map, and `/api/*` = the API.

| File | What it does |
| --- | --- |
| `ops/init-env.sh` | Write `.env` from `.env.example` with a generated password and the host's defaults. Safe to re-run: an existing `.env` is kept, and only missing keys are appended |
| `ops/build-web.sh [ref]` | Build the UW page (default: `origin/feat/uw-page`) into `GRT_WEB_DIST` with `npm ci && npm run build` |
| `ops/box-up.sh` | Start or restart everything: Docker, the stack, the tunnel loop, the backup loop, optional `caffeinate`. Idempotent. |
| `ops/box-down.sh` | Stop the tunnel, backup loop, `caffeinate` and containers. Data is kept. `--docker` also quits Docker Desktop (or stops dockerd on Linux). Never touches launchd. |
| `ops/box-status.sh` | What's running, the tunnel state and URL, heartbeat age, which process writes the archive |
| `ops/box-tunnel.sh` | cloudflared restart loop with backoff and a plain-language diagnosis when the edge is unreachable |
| `ops/backup.sh`, `ops/backup-loop.sh` | Daily DB dump and archive mirror |
| `ops/smoke.sh [base-url] [--test-alert]` | Checks: containers, heartbeat, schedule end dates, `/api/health`, UW page |
| `ops/box-lib.sh` | Shared helpers with the macOS/Linux differences (bash 3.2-safe) |
| `docker-compose.prod.yml` | The stack (Mac: used alone) |
| `docker-compose.linux.yml` | Linux-box override: host networking, everything on 127.0.0.1 |
| `ops/caddy/Caddyfile` | The proxy (forwards `/api/*` to `api:8000` only) |
| `ops/monitoring/` | Prometheus scrape configs (bridge and Linux host network), Grafana data source and dashboard (§12) |
| `db/migrations/0004_compression.sql` | Timescale compression for chunks older than 14 days |
| `db/migrations/0005_ingest_timings.sql` | `ingest_timings` hypertable for ingest latency ([contracts.md](contracts.md#ingest-latency)); additive and idempotent |

Paths outside the repo:

| | Mac | Linux box |
| --- | --- | --- |
| Checkout the stack runs from | `~/grt-deploy` (branch `feat/deploy`) | `/workspace/code/grt-deploy` |
| Raw archive | `~/grt-archive` (launchd writes, stack reads) | `/workspace/grt-archive` (stack recorder writes) |
| State: pid files, logs, tunnel status | `~/grt-deploy-state` | `/workspace/grt-run` |
| Quick-tunnel URL | `~/grt-deploy-state/tunnel-url.txt` | `/workspace/code/grt-tunnel-url.txt` |
| Web build | `~/grt-deploy-state/web-dist` | `/workspace/code/grt-web-dist` |
| Backups | `~/grt-backups` | `/workspace/grt-backups` |
| Docker data (images, DB volume) | Docker Desktop's VM disk | `/workspace/grt-docker` |

Don't run the deploy from your working checkout (`~/Desktop/coding/grt`): the deploy uses its own clone, `~/grt-deploy`, so `git pull` there never touches your own work.

## Compose project and volumes: never the dev stack's

Docker names containers and volumes after the compose project: `<project>-<service>-1` and `<project>_timescale-data`, `<project>_redis-data`, `<project>_caddy-data`, `<project>_caddy-config`. The dev stack (`docker-compose.yml`) is project **`grt`**, so on the Mac `grt_timescale-data` and `grt_redis-data` are **the dev database and dev Redis**.

| Host | Project | Database volume | Why |
| --- | --- | --- | --- |
| Mac | **`grt-prod`** | `grt-prod_timescale-data` | Separate from the dev stack's `grt_*` volumes |
| Linux box | **`grt`** | `grt_timescale-data` | The box's prod stack has used project `grt` since 6 Dec; keeping the name reattaches to its existing volumes |

How it resolves:

- `docker-compose.prod.yml` has `name: ${GRT_COMPOSE_PROJECT:-grt-prod}`.
- `ops/box-lib.sh` always exports `COMPOSE_PROJECT_NAME`, which beats the `name:` key: `GRT_COMPOSE_PROJECT` or `grt-prod` on macOS, and `GRT_COMPOSE_PROJECT` or `grt` on Linux. On macOS it refuses the name `grt`.
- On Linux, `sudo` resets the environment, so the scripts pass `COMPOSE_PROJECT_NAME`, `COMPOSE_PROFILES` and the other compose variables through explicitly (`sudo --preserve-env=...`).
- `ops/box-status.sh` and `ops/box-up.sh` print the project in use.

**Typing `docker compose` by hand:** on the Mac, `docker compose -f docker-compose.prod.yml ...` from `~/grt-deploy` resolves to `grt-prod` on its own. On the Linux box, make sure `.env` has `GRT_COMPOSE_PROJECT=grt` (`ops/init-env.sh` appends it if missing), or add `-p grt`. Otherwise a hand-typed command lands in an empty `grt-prod` project.

**Wrong-password guard (Mac):** if `grt-prod_timescale-data` already exists, `ops/box-up.sh` first starts only TimescaleDB and logs in the way the workers do, with `.env`'s `POSTGRES_USER`/`POSTGRES_PASSWORD`. If the login fails, it stops TimescaleDB and exits with a message instead of letting the workers crash-loop. Fix `.env`; never fix it by deleting the volume. (On the Linux box everything connects over 127.0.0.1, which the Postgres image trusts, so a password mismatch can't happen there.)

> **Never run `docker compose down -v`** (or `docker volume rm`) on either host. `-v` deletes the named volumes: the deploy's database, or, with the wrong project, the dev database. `ops/box-down.sh` only stops containers and keeps every volume.

**One-off cleanup on the Mac after the 6 Dec mix-up.** Before this fix the prod stack ran as project `grt` and attached to the dev volumes. Postgres rejected the prod password, so nothing was written to the dev database. The prod Redis did run on the dev Redis volume, so dev Redis may hold the prod poller's stream keys. The run left stopped prod containers in project `grt`, and the dev stack's `redis`/`timescale` containers were probably recreated with the prod settings. Remove only the leftover prod containers; no volumes are touched:

```sh
docker rm grt-poller-1 grt-processor-1 grt-static-refresh-1 grt-watchdog-1 grt-api-1 grt-proxy-1 2>/dev/null
cd ~/Desktop/coding/grt && docker compose up -d   # only if you use the dev stack: recreates its redis/timescale on the dev volumes
```

`grt_caddy-data` and `grt_caddy-config`, if that run created them, hold only Caddy's own state and can stay.

## Exactly one recorder per archive

Only one recorder may ever write an archive, and archive files are never overwritten or deleted.

**On the Mac (default, `GRT_RUN_RECORDER=0`):** the launchd agent `local.grt.recorder` (installed by `ops/install-recorder.sh`) stays the only writer of `~/grt-archive`, and launchd is left alone. The stack's `recorder` service is in the compose profile `recorder` and doesn't start. Every stack service mounts `~/grt-archive` **read-only**:

- The poller reads new files and keeps its progress in Redis (`<stream>:published:v1` / `<stream>:skipped:v1` sets), not in the archive.
- The static refresh, processor, API and watchdog only read.
- The watchdog checks `~/grt-archive/heartbeat.json`, whoever writes it, so heartbeat alerts keep working without a recorder container. `ops/box-up.sh` warns when that heartbeat is older than 120 s (the launchd agent isn't running or the Mac just woke), and `ops/box-status.sh` shows the launchd state.

`ops/box-up.sh` also stops a stack recorder container left over from an earlier run with `GRT_RUN_RECORDER=1`.

**Handover (not the default; only if you want the container to record on the Mac instead of launchd).** There is a gap of under a minute (the recorder polls every 15 s) while the writers swap:

```sh
cd ~/grt-deploy
launchctl bootout gui/$(id -u)/local.grt.recorder   # stop the launchd recorder (the plist stays installed)
pgrep -fl recorder.recorder                         # must print nothing
sed -i '' 's/^GRT_RUN_RECORDER=.*/GRT_RUN_RECORDER=1/' .env
ops/box-up.sh                                       # starts the recorder container; waits for a fresh heartbeat
```

Going back: set `GRT_RUN_RECORDER=0` and run `ops/box-up.sh` (stops the container), then `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.grt.recorder.plist`. With `GRT_RUN_RECORDER=1`, `ops/box-up.sh` **refuses to start** while any other `python -m recorder.recorder` process runs (the launchd agent, or the old `grt-recorder/run.sh` loop on Linux).

**On the Linux box (`GRT_RUN_RECORDER=1`):** the stack's recorder container is the only writer of `/workspace/grt-archive`. The old `/workspace/grt-recorder/run.sh` loop must stay stopped; leave its files alone. The two hosts write **separate archives**, so the Mac and the Linux box recording at the same time is fine and gives two copies.

## 1. One-time setup on the Mac (all free)

Already installed: Docker Desktop, Homebrew, `uv`, `node@22`, Python 3.11, git. Add:

```sh
brew install cloudflared            # Cloudflare's tunnel client; quick tunnels need no account
brew install node@22                # skip if present; keg-only, the scripts find /opt/homebrew/opt/node@22/bin
git clone -b feat/deploy https://github.com/defAaron/grt.git ~/grt-deploy
cd ~/grt-deploy
ops/init-env.sh                     # writes .env (chmod 600): password, GRT_POLLER_SINCE_MS=now, Mac paths
ops/build-web.sh                    # UW page from origin/feat/uw-page -> ~/grt-deploy-state/web-dist
```

Open Docker Desktop once by hand (`open -a Docker`) and accept its first-run prompts; personal use is free. Docker Desktop shares `/Users` with containers by default, so `~/grt-archive` and `~/grt-deploy-state` mount without extra settings. If you changed **Settings → Resources → File sharing**, make sure `/Users/aarondutta` (or `/Users`) is still listed.

After PR #28 merges, build from `main` instead: `ops/build-web.sh origin/main`.

## 2. Settings (`.env`, gitignored)

`ops/init-env.sh` fills in what's needed. Optional, by hand (`nano .env`):

- `GRT_ALERT_WEBHOOK`: a free Discord or Slack incoming webhook URL. **Not set yet.** Without it the watchdog logs `GRT_ALERT_WEBHOOK is not set; alerts are only logged` and keeps running, and `smoke.sh --test-alert` reports that nothing was delivered.
- `GRT_CAFFEINATE=1`: while on AC power, `ops/box-up.sh` runs `caffeinate -i -s` so the Mac doesn't idle-sleep. On battery it's skipped. **It can't stop sleep when the lid closes**; a closed lid still pauses everything.
- `GRT_TUNNEL`: `quick` (default), `named` (§5), or `off` (local only).
- `GRT_MONITORING`, `GRT_GRAFANA_ADMIN_PASSWORD`: Prometheus + Grafana on 127.0.0.1 (§12). `ops/init-env.sh` generates the password.

Never commit `.env`. Cloudflare credentials (`TUNNEL_TOKEN`, `~/.cloudflared/*`) also stay out of the repo.

## 3. Start, restart after wake, stop

```sh
cd ~/grt-deploy
ops/box-up.sh       # after every wake or reboot; safe to re-run at any time
ops/box-status.sh   # what's running, the public URL, heartbeat age, archive writer
ops/box-down.sh     # stop (DB volume and archive kept); --docker also quits Docker Desktop
```

`ops/box-up.sh` does these steps in order:

1. Checks `.env` (else: run `ops/init-env.sh`) and prints the compose project (`grt-prod` on the Mac).
2. Starts Docker Desktop if needed (`open -a Docker`, waits up to 3 minutes for `docker info`).
3. Recorder check (above).
4. Checks the web build exists (else: run `ops/build-web.sh`).
5. If the database volume already exists, checks that it accepts `.env`'s login (above), then runs `docker compose -f docker-compose.prod.yml up -d --build --remove-orphans`.
6. Starts the tunnel loop and the backup loop in the background (they survive closing the terminal), and `caffeinate` if enabled and on AC power.
7. Waits up to 90 s for the tunnel's first result, then prints the status.

Containers have `restart: unless-stopped`, so they come back by themselves when Docker Desktop starts. After a wake the background loops are usually still alive: `ops/box-up.sh` leaves a running tunnel loop alone, and cloudflared reconnects by itself (the quick-tunnel URL normally stays the same while that cloudflared process lives). If the status isn't `CONNECTED` after a minute, run `ops/box-down.sh && ops/box-up.sh` for a fresh tunnel, which **gets a new URL**. After a reboot the URL is always new.

Logs: `~/grt-deploy-state/tunnel.log` (cloudflared), `tunnel-loop.log`, `backup.log`. Container logs: `docker compose -f docker-compose.prod.yml logs -f --tail=50 <service>`. Launchd recorder: `~/Library/Logs/grt-recorder.log`.

## 4. When the tunnel can't connect (eduroam)

`ops/box-tunnel.sh` gives each cloudflared attempt `GRT_TUNNEL_CONNECT_SECS` (default 60 s) to register with Cloudflare's edge. If it doesn't, it stops that attempt, deletes the stale URL file, writes a diagnosis to `~/grt-deploy-state/tunnel-status.txt`, and retries after 15 s, 30 s, 60 s, … up to 15 minutes between tries. It never loops silently. The status line looks like:

```
UNREACHABLE (attempt 3, retry in 60 s): Cloudflare's tunnel edge is unreachable from this network (outbound port 7844 TCP/UDP looks blocked). Campus Wi-Fi such as eduroam and some VMs block tunnels: try another network, e.g. a phone hotspot.
```

Campus Wi-Fi (eduroam) may block the tunnel's outbound port 7844. If it does:

1. Switch the Mac to another network (a phone hotspot works).
2. Run `ops/box-up.sh` (or wait for the next retry).
3. Check that `ops/box-status.sh` shows `CONNECTED https://<words>.trycloudflare.com`.

The local site at `http://127.0.0.1:8080` works either way.

## 5. Public access: quick tunnel now, named tunnel later

**Quick tunnel (default, `GRT_TUNNEL=quick`, no account).** `cloudflared tunnel --url http://127.0.0.1:8080` gets a random `https://<words>.trycloudflare.com` URL, saved to `~/grt-deploy-state/tunnel-url.txt`.

- **The URL changes every time cloudflared restarts**: every reboot, `ops/box-down.sh && ops/box-up.sh`, or failed connection attempt that the loop retries. Re-share it each time (`cat ~/grt-deploy-state/tunnel-url.txt`).
- Cloudflare offers trycloudflare for testing, with no uptime guarantee.

**Named tunnel (stable hostname, e.g. `bus.aarondutta.com`; needs a free Cloudflare account and a domain you already own).** All free:

1. Create a free Cloudflare account. Add the domain on the Free plan.
2. At the registrar, change the domain's nameservers to the two Cloudflare shows (the registration stays where it is). Wait until Cloudflare says the domain is active.
3. On the Mac. `login` opens a browser and saves `~/.cloudflared/cert.pem`; `create` saves the tunnel credentials JSON there too. Both stay out of the repo.

   ```sh
   cloudflared tunnel login
   cloudflared tunnel create grt
   cloudflared tunnel route dns grt bus.aarondutta.com    # creates the CNAME in Cloudflare DNS
   cat > ~/.cloudflared/config.yml <<'YML'
   tunnel: grt
   credentials-file: /Users/aarondutta/.cloudflared/<TUNNEL-ID>.json
   ingress:
     - hostname: bus.aarondutta.com
       service: http://127.0.0.1:8080
     - service: http_status:404
   YML
   ```

4. In `.env`, set `GRT_TUNNEL=named` and `GRT_TUNNEL_NAME=grt`. Then run `ops/box-down.sh && ops/box-up.sh`.

   **Token alternative:** create the tunnel in the Cloudflare dashboard (Zero Trust → Networks → Tunnels), add a public hostname pointing to `http://127.0.0.1:8080`, put the token in `.env` as `TUNNEL_TOKEN=...`, and set `GRT_TUNNEL=named`.

5. Check with `ops/smoke.sh https://bus.aarondutta.com`.

A named tunnel uses the same edge port 7844, so the eduroam note in §4 still applies.

## 6. Verification checklist

Run `ops/smoke.sh` (it defaults to the quick-tunnel URL), `ops/smoke.sh http://127.0.0.1:8080` (local only), or `ops/smoke.sh <base-url>`. Exit code 0 means all of its checks passed.

- [ ] **Containers:** `ops/box-status.sh` shows redis, timescale, api and proxy `healthy`, and poller, processor, static-refresh and watchdog `Up`. On the Mac there is **no** recorder container.
- [ ] **Archive writer:** `ops/box-status.sh` says `archive writer: external (GRT_RUN_RECORDER=0)` with launchd `state = running`, and doesn't warn about a stack recorder.
- [ ] **Heartbeat fresh, and stays fresh for hours:** `smoke.sh` reports `heartbeat.ok: true`. That means the age is ≤ 120 s **and** the last cycle fetched at least one feed (the recorder writes a heartbeat even when every fetch fails). New files keep appearing: `find ~/grt-archive/rt -mmin -5 -type f | wc -l`.
- [ ] **Expiry check:** `static.bus_static.service_end` is `"2027-04-25"` (or later, once GRT publishes the next zip). The watchdog pages 7 days before the end, about 18 Apr 2027.
- [ ] **Test alert** (once `GRT_ALERT_WEBHOOK` is set): `ops/smoke.sh "$(cat ~/grt-deploy-state/tunnel-url.txt)" --test-alert` reports `test_alert.delivered: true`, and a `[TEST] grt deploy check` message appears in the channel.
- [ ] **Tunnel:** `cat ~/grt-deploy-state/tunnel-status.txt` says `CONNECTED`.
- [ ] **API over HTTPS:** `<base-url>/api/health` returns `"database": true`. `"status": "ok"` means the feeds are fresh.
- [ ] **UW page:** `<base-url>/` returns HTTP 200, the bundle has the disclaimer (`smoke.sh` checks), and the page works on a phone on mobile data.
- [ ] **Backups:** `ops/backup.sh` runs one now; `ls ~/grt-backups/db` shows a `.dump`.
- [ ] **Compression jobs:** `docker compose -f docker-compose.prod.yml exec timescale psql -U grt -d grt -c "SELECT hypertable_name FROM timescaledb_information.jobs WHERE proc_name = 'policy_compression';"` lists three hypertables.

## 7. Fill the database from the archive (backfill)

The live poller only streams files fetched after `GRT_POLLER_SINCE_MS` (set by `ops/init-env.sh` to the time you ran it). Older archived files load with the repo's backfill. Inserts are idempotent upserts, so re-running is safe. Keep the Mac awake and on AC power for long runs.

```sh
cd ~/grt-deploy && set -a && . ./.env && set +a
mkdir -p ~/grt-deploy-state/backfill
C="docker compose -f docker-compose.prod.yml run --rm -T -v $HOME/grt-deploy-state/backfill:/backfill"
$C processor processor.backfill manifest --archive /archive --until-ms "$GRT_POLLER_SINCE_MS" --out /backfill/manifest.csv
$C processor processor.backfill run --manifest /backfill/manifest.csv --day 2026-12-06   # one UTC day; repeat --day, or omit it for all days
```

(On the Linux box, add `-f docker-compose.linux.yml`, use `sudo` if needed, and put the backfill dir under `/workspace/grt-run`.)

**Other archives (grokbot, the Linux box):** copy each into its own directory, e.g. `~/grt-import/<name>`, with `rsync -a --ignore-existing --exclude heartbeat.json --exclude '.*'`. **Never copy into `~/grt-archive`.** Then add `-v $HOME/grt-import:/import:ro` to `$C` and run, in this order:

1. `ingest.static_refresh --archive /import/<name>`, once per archive.
2. `processor.backfill manifest --archive /archive --archive /import/<name> ...`

## 8. Backups and restore

`ops/backup-loop.sh` (started by `ops/box-up.sh`) runs `ops/backup.sh` once a day after `GRT_BACKUP_AT` (default 04:30). If the Mac was asleep then, the backup runs within about 10 minutes of waking (the loop checks every 10 minutes). Each run:

- writes `pg_dump -Fc` to `~/grt-backups/db/grt-<UTC time>.dump` and keeps 14 days (`GRT_BACKUP_KEEP_DAYS`);
- mirrors the archive into `~/grt-backups/archive` with `rsync --ignore-existing` (never overwrites, never prunes; skips `heartbeat.json`);
- if `GRT_BACKUP_REMOTE` is set (an `rsync` target such as `user@host:/path`), pushes there too.

Backups on the same disk don't survive losing the disk; the Linux box's own archive is the off-Mac copy of the recording. Run `ops/backup.sh` by hand any time.

> **Stage 5c evaluation export (Wed 23 Dec): don't use the restore below.** It is disaster recovery: it stops the live services and switches them to `grt_restore`. For the model evaluation, restore into `grt_restore` next to the live database, with nothing stopped and `GRT_DB` unchanged, export with `grt-export-eval --docker-compose` (TimescaleDB has no host port on the Mac), then drop `grt_restore`. Follow the [Wed 23 Dec runbook](stages.md#wed-23-dec-runbook).

**Restore the database (disaster recovery only):**

```sh
cd ~/grt-deploy && D() { docker compose -f docker-compose.prod.yml "$@"; }   # a function: zsh doesn't word-split "$D"
D stop poller processor static-refresh watchdog api
D exec -T timescale psql -U grt -d postgres -c "DROP DATABASE IF EXISTS grt_restore;" -c "CREATE DATABASE grt_restore;"
D exec -T timescale psql -U grt -d grt_restore -c "CREATE EXTENSION IF NOT EXISTS timescaledb;" -c "SELECT timescaledb_pre_restore();"
D exec -T timescale pg_restore -U grt -d grt_restore --no-owner < ~/grt-backups/db/grt-<stamp>.dump
D exec -T timescale psql -U grt -d grt_restore -c "SELECT timescaledb_post_restore();"
# Check row counts, set GRT_DB=grt_restore in .env, then:
ops/box-up.sh
```

**Restore the archive:** `rsync -a --ignore-existing ~/grt-backups/archive/ ~/grt-archive/`. This only adds missing files. If the database is lost entirely, the archive alone rebuilds it (§7).

## 9. Updates and rollback

**Update:**

```sh
cd ~/grt-deploy && git pull && ops/box-up.sh
ops/build-web.sh                     # only when the page changed
```

It rebuilds and restarts only what changed. New migrations don't run on an existing database volume; apply them by hand:

```sh
docker compose -f docker-compose.prod.yml exec -T timescale psql -U grt -d grt -v ON_ERROR_STOP=1 < db/migrations/<file>.sql
```

For example, `0005_ingest_timings.sql` only creates the new `ingest_timings` table and is safe to re-run. Apply it to the database the processor writes (`GRT_DB` if set, such as `grt_backfill`; change `-d`), then let `ops/box-up.sh` rebuild and restart the processor so it starts recording timings. Until it is applied, the new processor keeps ingesting and logs `ingest_timings missing` once. Report with `docker compose -f docker-compose.prod.yml exec processor /app/.venv/bin/python -m quality.ingest_latency --since <date> --until <date>`.

**Rollback:**

```sh
git log --oneline -5
git checkout <good-sha>
ops/box-up.sh && ops/smoke.sh
```

- A rollback never touches the archive or launchd.
- Migrations only go forward. To undo compression: `SELECT remove_compression_policy('<table>');` then `SELECT decompress_chunk(c, true) FROM show_chunks('<table>') c;`. For anything worse, restore a dump (§8).
- **Take the Mac off the internet entirely:** `ops/box-down.sh --docker`. The launchd recorder keeps recording, exactly as before this deploy. To remove the deploy, also delete `~/grt-deploy`, `~/grt-deploy-state` and, only after a backup (§8) and after checking the name says `grt-prod`, the deploy's volumes: `docker volume rm grt-prod_timescale-data grt-prod_redis-data grt-prod_caddy-data grt-prod_caddy-config`. Never `docker compose down -v`, never a `grt_*` volume on the Mac (dev), and never delete `~/grt-archive`.

### Fallback without Docker (native Homebrew; documented, not tested)

If Docker Desktop can't run, the same services run natively. All of it is free:

```sh
brew install redis caddy cloudflared
brew tap timescale/tap && brew install timescaledb postgresql@16   # TimescaleDB's own tap; follow its post-install notes (timescaledb-tune, timescaledb_move.sh)
brew services start redis && brew services start postgresql@16
createuser -s grt && createdb -O grt grt
for f in db/migrations/*.sql; do psql -d grt -v ON_ERROR_STOP=1 -f "$f"; done
uv sync --locked
set -a && . ./.env && set +a && export PGHOST=127.0.0.1 PGUSER=grt PGDATABASE=grt
A=~/grt-archive R=redis://127.0.0.1:6379/0
# one terminal (or tmux window) each; none of them writes the archive:
uv run python -m ingest.poller --archive $A --redis-url $R --watch --since-ms "$GRT_POLLER_SINCE_MS"
uv run python -m processor --redis-url $R --consumer prod
uv run python -m ingest.static_refresh --archive $A --daily
uv run python -m quality.watchdog --archive $A --every 60
uv run python -m api --host 127.0.0.1 --port 8000
GRT_BIND=127.0.0.1 GRT_API_UPSTREAM=127.0.0.1:8000 caddy run --config ops/caddy/Caddyfile   # serves /srv: edit the root line to ~/grt-deploy-state/web-dist
cloudflared tunnel --url http://127.0.0.1:8080
```

The launchd recorder stays the only writer, as with Docker. `ops/box-*.sh` assume Docker, so in this mode start and stop things by hand.

## 10. The Linux box: backup recorder

The Linux box (Debian 13, no systemd, passwordless sudo, data on `/workspace`) keeps running the stack from `/workspace/code/grt-deploy`, **including its recorder**, so recording continues while the Mac sleeps. Its archive `/workspace/grt-archive` is separate from the Mac's.

- **Networking:** the VM's bridge network drops container DNS and container-to-container TCP, so `ops/box-lib.sh` adds `docker-compose.linux.yml` (`network_mode: host`, everything on 127.0.0.1: Redis 6379, TimescaleDB 5432, API 8000, proxy 8080).
- **Docker:** `docker.io` and `docker-compose` from Debian apt. Nothing starts dockerd at boot; `ops/box-up.sh` starts it with `--data-root /workspace/grt-docker` and uses `sudo -n docker` when needed.
- **Compose project `grt`** (volumes `grt_timescale-data`, `grt_redis-data`, ...), kept from 6 Dec; see "Compose project and volumes".
- **Commands:** the same `ops/box-up.sh` / `box-status.sh` / `box-down.sh [--docker]` / `smoke.sh`, with the Linux paths from the table at the top. Set `GRT_TUNNEL=off` there to stop the failing tunnel loop.
- **Tunnel blocked (observed 6 Dec, 18:05 EST):** cloudflared got a quick-tunnel URL but couldn't reach Cloudflare's edge. QUIC timed out, HTTP/2 to port 7844 ended in `TLS handshake with edge error: EOF`, and the edge address resolved to 198.18.0.1. This VM's outbound filter blocks tunnels, whatever the configuration. Every local check through `http://127.0.0.1:8080` passed. That's why the Mac is the public host.
- **Its archive into the Mac's database:** copy it to the Mac with `rsync -a --ignore-existing box:/workspace/grt-archive/ ~/grt-import/linux-box/` and backfill it (§7). Never into `~/grt-archive`.

## 11. Limitations (honest)

- **Awake-only.** When the Mac sleeps (lid closed, idle on battery, shutdown), the site and the Mac's recorder stop and the Mac archive has a gap; the Linux box keeps recording. Nothing restarts the tunnel until `ops/box-up.sh` runs. `caffeinate` only prevents idle sleep on AC power.
- **Quick-tunnel URLs change on every restart**, and trycloudflare is for testing, with no uptime guarantee. Use a named tunnel (§5) for anything posted publicly.
- **eduroam may block the tunnel** (§4). The scripts diagnose it; the fix is another network.
- Backups sit on the same disk unless copied off (§8).
- **Monitoring sleeps with the Mac** (§12). Prometheus can't see what happened while it was asleep, so uptime panels count those minutes as down instead of guessing.
- The Mac setup was written and tested on Linux with macOS command stand-ins (bash 3.2, fake `uname`/`docker`/`launchctl`/`pmset`/`cloudflared`); the first real run is on the Mac.
- **Tests:** never point `GRT_TEST_REDIS_URL` at a stack's Redis. The fixture flushes the database in the URL, and `test_processor_waits_out_an_idle_stream` always uses database 0, the live streams. Use a throwaway Redis: `docker run -d --rm -p 127.0.0.1:6390:6379 --name grt-test-redis redis:7.4-alpine` and `GRT_TEST_REDIS_URL=redis://127.0.0.1:6390/0`. `GRT_TEST_PG_DSN` takes a keyword DSN such as `host=127.0.0.1 port=5490 user=t password=t dbname=t`; each test creates and drops its own database.

## 12. Monitoring (Prometheus + Grafana, localhost only)

Free and self-hosted: the official `prom/prometheus` and `grafana/grafana` (OSS) images, with no accounts and no hosted service. They're in the compose profile `monitoring`. `ops/box-up.sh` turns it on by default on the Mac (`GRT_MONITORING=1`) once `.env` has `GRT_GRAFANA_ADMIN_PASSWORD`; without it, monitoring stays off and `box-up.sh` says so. It's off on the Linux box unless you set `GRT_MONITORING=1` there. The Linux override runs both on the host network, bound to 127.0.0.1.

**Turn it on after merging (Mac, zsh):**

```sh
cd ~/grt-deploy && git pull --ff-only
ops/init-env.sh      # appends a generated GRT_GRAFANA_ADMIN_PASSWORD to .env; existing lines are unchanged
ops/box-up.sh        # rebuilds the ingest image (metrics code) and starts prometheus + grafana
curl -fsS http://127.0.0.1:9090/-/ready                     # Prometheus: "Prometheus Server is Ready."
curl -fsS http://127.0.0.1:3000/api/health                  # Grafana: {"database":"ok",...}
curl -s http://127.0.0.1:9090/api/v1/targets | python3 -c 'import json,sys; [print(t["labels"]["job"], t["health"]) for t in json.load(sys.stdin)["data"]["activeTargets"]]'
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/api/metrics   # 404: metrics are not on the proxy
open http://127.0.0.1:3000                                   # dashboard "GRT pipeline"
```

If you ran `ops/box-up.sh` before `ops/init-env.sh`, just run `ops/box-up.sh` again. The first start downloads the two images. Expected target health: `poller`, `processor`, `api` and `prometheus` all `up`. If you haven't applied `db/migrations/0005_ingest_timings.sql` yet (§9; it's separate from monitoring), do that too.

**Access.** Grafana is on `http://127.0.0.1:3000` and Prometheus on `http://127.0.0.1:9090`. Both are published on 127.0.0.1 only, never through the Caddy proxy or the tunnel. Grafana lets anyone who can open that address on this Mac *view* dashboards without logging in. To edit, log in as `admin` with `GRT_GRAFANA_ADMIN_PASSWORD` from `.env`. That password only takes effect when the `grafana-data` volume is first created. To change it later: `set -a; . ./.env; set +a; docker compose -f docker-compose.prod.yml exec grafana grafana cli admin reset-admin-password "$GRT_GRAFANA_ADMIN_PASSWORD"`. The dashboard and data source are provisioned from `ops/monitoring/`; edit the JSON there, because changes in the UI aren't saved.

**Where metrics come from.** The poller, processor and API each serve `/metrics` from `prometheus_client`'s own HTTP server on a separate port: 9811, 9812 and 9813 (`GRT_METRICS_PORT`). Nothing publishes those ports. On the Mac they're reachable only inside the stack's network; on the Linux box they bind 127.0.0.1. The proxy forwards `/api/*` only to `api:8000`, and the FastAPI app has no `/metrics` route, so `/api/metrics` answers 404 locally and through the tunnel. Tests check the Caddyfile's only upstream, the app's routes, and that every published port is on 127.0.0.1. A metrics failure, such as a port already in use or a Redis error while sampling stream lag, is logged once and never stops or slows ingest. Stream formats, the archive, database writes and API responses are unchanged.

| Metric | From | Meaning |
| --- | --- | --- |
| `grt_poller_published_total{feed}` | poller | Archive snapshots published to Redis |
| `grt_poller_skipped_total{feed,reason}` | poller | Files skipped as `empty` or `unreadable` |
| `grt_poller_last_published_fetch_timestamp_seconds{feed}` | poller | Recorder fetch time of the newest published snapshot |
| `grt_poller_scans_total`, `grt_poller_last_scan_timestamp_seconds` | poller | Archive passes (every 15 s) |
| `grt_stream_length{stream}`, `grt_stream_group_lag{stream,group}`, `grt_stream_group_pending{stream,group}` | poller | XLEN and XINFO GROUPS, sampled after each pass |
| `grt_processor_snapshots_total{feed}` | processor | Snapshots committed from the stream (bus/ION TU and VP) |
| `grt_processor_predictions_total{feed}` | processor | `stop_arrival_facts` rows with a prediction, summed per committed snapshot (same as `ingest_timings.predictions`) |
| `grt_processor_undecodable_total{stream}` | processor | Entries acknowledged without processing |
| `grt_processor_last_header_timestamp_seconds{feed}` | processor | `header.timestamp` (GRT clock) of the newest committed snapshot; feed freshness |
| `grt_processor_last_fetch_timestamp_seconds{feed}`, `grt_processor_last_commit_timestamp_seconds{feed}` | processor | Fetch and commit time of the newest committed snapshot |
| `grt_processor_stream_to_commit_seconds{feed}` | processor | Histogram: Redis XADD (stream entry ID) → COMMIT = `ingest_timings` `committed_at − published_at` |
| `grt_processor_process_seconds{feed}` | processor | Histogram: processor start → COMMIT on a monotonic clock = `ingest_timings.process_ms` |
| `grt_processor_fetch_to_commit_seconds{feed}` | processor | Histogram: recorder fetch → COMMIT = `committed_at − fetched_at` (ingest latency) |
| `grt_processor_negative_latency_total{feed,stage}` | processor | Latencies below zero (clock skew), counted instead of observed |
| `grt_api_requests_total{route,method,status}` | API | Requests by route template (`/stop/{stop_id}`, not the ID), method and status |
| `grt_api_request_duration_seconds{route,method}` | API | Histogram of request handling time |
| `up{job}` | Prometheus | 1 if the last scrape of the job succeeded |

**Processing latency.** The dashboard's "p50 / p99 processing latency" is **stream to commit**: from the Redis XADD of the snapshot (the stream entry ID, Redis clock) to the processor's COMMIT (processor clock). It's the same definition as `ingest_timings` `committed_at − published_at` ([contracts.md](contracts.md#ingest-latency)). Redis and the processor share one clock: the Docker VM on the Mac, the kernel on the Linux box. The processor-only transaction time (`process`, monotonic) and fetch → commit (which includes the poller's 15 s rescan and, on the Mac, compares the macOS clock with the Docker VM's) have their own panels. Panel percentiles come from `histogram_quantile()` over 5-minute bucket rates, so they're interpolated within histogram buckets. For a quoted figure use `grt-latency`, which gives exact nearest-rank percentiles from the stored rows, and name the stage and the date window.

**Uptime (honest, wall-clock).** Prometheus runs on the same Mac and sleeps with it, so it records nothing while the Mac is asleep. `avg(up)` or `avg_over_time(...)` would average only the samples that exist and silently skip sleep time. The dashboard instead divides by the length of the selected range in minutes:

```
pipeline uptime (feed F) =
  clamp_max(
    sum_over_time(
      ( (time() - max(max_over_time(grt_processor_last_header_timestamp_seconds{feed="F"}[1m]))) < bool 90 )
    [$__range:1m])
    / ($__range_s / 60),
  1)

scrape uptime (job J) =
  clamp_max(sum_over_time((max(max_over_time(up{job="J"}[1m])) == bool 1)[$__range:1m]) / ($__range_s / 60), 1)
```

The range is cut into 1-minute buckets of wall-clock time. A bucket counts as **up** for a feed only if Prometheus has a sample from inside that minute and, at the minute's end, the newest committed snapshot's `header.timestamp` is at most 90 s old (the watchdog's and `/health`'s `STALE_SECONDS`). For a job, a bucket counts as up if at least one scrape in that minute succeeded. Every other minute counts as down, whether the Mac was asleep, Docker or Prometheus was stopped, or the feed was stale. That's because the denominator is the number of minutes in the range, not the number of samples. Minutes before monitoring was first started also count as down, so pick a range that starts after it. The `[1m]` range selectors (not instant lookups) stop the last sample before a gap from counting for the minutes after it. `clamp_max(…, 1)` only absorbs the one extra bucket at the range's edge. The dashboard shows bus positions and bus trip updates (pipeline uptime) and the processor and API (scrape uptime). Prometheus keeps 90 days (`--storage.tsdb.retention.time=90d`), so ranges longer than that undercount.

**Predictions per week.** The dashboard shows `sum(increase(grt_processor_predictions_total[7d]))` and hourly bars. `increase()` handles processor restarts but extrapolates at the window edges, so it's approximate. The stored weekly count comes from `grt-latency` (`stop_arrival_facts`).

**Resources.** `mem_limit` is 512 MB for Prometheus and 384 MB for Grafana. Data lives in the volumes `<project>_prometheus-data` and `<project>_grafana-data` (`grt-prod_*` on the Mac); `ops/box-down.sh` stops both and keeps the volumes. **Turn it off:** set `GRT_MONITORING=0` in `.env`, then `docker compose -f docker-compose.prod.yml --profile monitoring stop prometheus grafana`. The workers keep serving `/metrics` internally, which costs nothing when nobody scrapes it.
