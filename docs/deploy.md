# Deploy runbook (Stage 5a): this box behind a Cloudflare Tunnel

Everything is free: no VPS, no card, no paid service. The stack runs on Aaron's Linux box: Debian 13, no systemd, `box` has passwordless sudo, and data lives on `/workspace`. It's reachable through a Cloudflare Tunnel, and no inbound ports are opened. The box is **best-effort**. Whenever it sleeps or restarts, the site, the API, and the recorder all stop, and the archive has a gap for that time. After a restart, run `ops/box-up.sh`. That one command brings everything back.

**How it runs:** Docker Compose (`docker-compose.prod.yml`) with **host networking**. Docker installs and runs on this box: `docker.io` and `docker-compose` from Debian apt; `docker run hello-world` worked on 6 Dec. But the default bridge network doesn't work on this VM: container DNS and container-to-container TCP time out. So every service uses `network_mode: host` and binds to **127.0.0.1 only**:

| Service | Address |
| --- | --- |
| Redis | 127.0.0.1:6379 |
| TimescaleDB 2.17.2 (pg16) | 127.0.0.1:5432 |
| API | 127.0.0.1:8000 |
| proxy (Caddy, plain HTTP) | 127.0.0.1:8080 |

Caddy serves `/` = the UW "Is my bus late?" page, `/map` = the live map, and `/api/*` = the API. `cloudflared` runs on the host, connects *out* to Cloudflare, and forwards public HTTPS to the proxy. Cloudflare terminates TLS.

| File | What it does |
| --- | --- |
| `ops/box-up.sh` | Start or restart everything: dockerd, the stack, the tunnel, and the backup loop. Idempotent. |
| `ops/box-down.sh` | Stop the tunnel, the backup loop, and the containers. Data is kept. `--dockerd` also stops dockerd. |
| `ops/box-status.sh` | Show what's running: containers, tunnel and URL, backup loop, heartbeat age |
| `ops/box-tunnel.sh` | cloudflared restart loop. Writes the quick-tunnel URL to `/workspace/code/grt-tunnel-url.txt`. |
| `ops/backup.sh`, `ops/backup-loop.sh` | Daily DB dump and archive mirror. The loop replaces cron, which this box doesn't have. |
| `ops/smoke.sh [base-url]` | Checks: containers, heartbeat, schedule end dates, `/api/health`, UW page |
| `python -m quality.status` | The heartbeat, expiry, and `--test-alert` check that `smoke.sh` runs |
| `docker-compose.prod.yml`, `ops/caddy/Caddyfile` | The stack and the local proxy |
| `db/migrations/0004_compression.sql` | Timescale compression for chunks older than 14 days |

Paths outside the repo:

| Path | Contents |
| --- | --- |
| `/workspace/grt-archive` | Raw archive |
| `/workspace/grt-run` | Pid files and logs |
| `/workspace/grt-docker` | Docker data root: images and the database volume |
| `/workspace/grt-backups` | Backups |
| `/workspace/code/grt-tunnel-url.txt` | Current quick-tunnel URL |

## Exactly one recorder

Only one recorder may ever write `/workspace/grt-archive`. The stack's `recorder` container replaces the old `/workspace/grt-recorder/run.sh` loop. Leave that loop's files alone, but **never run it while the stack is up**.

`ops/box-up.sh` refuses to start if it finds any other `python -m recorder.recorder` or `grt-recorder/run.sh` process. `ops/box-status.sh` warns about them. Check by hand with:

```sh
pgrep -af 'recorder\.recorder|grt-recorder/run\.sh'
```

Shells that merely mention those words match too, so look at the commands it prints. The recorder container runs as `box` (uid 1000), so new files have the same owner as the existing archive. Files are never overwritten.

## 1. One-time setup

```sh
# Docker (free, Debian apt). ops/box-up.sh also installs it if it's missing.
sudo apt-get update && sudo apt-get install -y docker.io docker-compose rsync

# cloudflared (free; official release binary, checked against the SHA-256 in the release notes)
V=$(curl -fsSL https://api.github.com/repos/cloudflare/cloudflared/releases/latest | python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"])')
mkdir -p ~/.local/bin
curl -fsSLo /tmp/cloudflared https://github.com/cloudflare/cloudflared/releases/download/$V/cloudflared-linux-amd64
sha256sum /tmp/cloudflared        # compare with "cloudflared-linux-amd64: <sha>" in the $V release notes
install -m 0755 /tmp/cloudflared ~/.local/bin/cloudflared && cloudflared --version

# Web build served at / (the UW page; until PR #28 merges, build it from the feat/uw-page branch)
cd /workspace/code/grt && git fetch && git worktree add ../grt-uwpage origin/feat/uw-page
cd ../grt-uwpage/web && npm ci && npm run build && rm -rf /workspace/code/grt-web-dist && cp -r dist /workspace/code/grt-web-dist
```

## 2. Settings (`.env`, gitignored)

```sh
cd /workspace/code/grt-deploy          # the checkout the stack runs from
cp .env.example .env && chmod 600 .env
openssl rand -hex 24                   # paste as POSTGRES_PASSWORD
nano .env
```

Set these:

- `POSTGRES_PASSWORD`
- `GRT_ARCHIVE_DIR=/workspace/grt-archive`
- `GRT_WEB_DIST=/workspace/code/grt-web-dist`
- `GRT_POLLER_SINCE_MS=$(date +%s%3N)`, the time of the first start, so the live poller streams only new files (older ones go through the backfill in §6)
- `GRT_TUNNEL=quick`
- `GRT_ALERT_WEBHOOK`: a free Discord or Slack incoming webhook. Without it the watchdog logs `GRT_ALERT_WEBHOOK is not set; alerts are only logged` and keeps running.

Never commit `.env`. Cloudflare credentials (`TUNNEL_TOKEN`, `~/.cloudflared/*`) also stay out of the repo.

## 3. Start, restart after a box restart, stop

```sh
cd /workspace/code/grt-deploy
ops/box-up.sh       # after every box restart or wake-up; safe to re-run at any time
ops/box-status.sh   # what's running, the public URL, heartbeat age
ops/box-down.sh     # stop (volumes and archive kept); --dockerd also stops dockerd
```

`ops/box-up.sh` does these steps in order:

1. Starts `dockerd` with `--data-root /workspace/grt-docker`. Nothing starts it at boot here.
2. Checks for other recorders.
3. Runs `docker compose up -d --build`.
4. Starts the tunnel loop and the backup loop with `setsid nohup`, so they outlive the terminal.
5. Waits for a fresh heartbeat and the tunnel URL, then prints the status.

Containers have `restart: unless-stopped`, so they come back by themselves whenever dockerd starts.

Logs are in `/workspace/grt-run/*.log` (dockerd, tunnel, backup). Container logs: `sudo docker compose -f docker-compose.prod.yml logs -f --tail=50 <service>`. Running `docker` needs `sudo` unless `box` is in the `docker` group; the scripts use `sudo -n` automatically.

## 4. Public access: quick tunnel now, named tunnel later

**Quick tunnel (no account; the default, `GRT_TUNNEL=quick`).** `ops/box-tunnel.sh` runs `cloudflared tunnel --url http://127.0.0.1:8080` and writes the random `https://<words>.trycloudflare.com` URL to `/workspace/code/grt-tunnel-url.txt`.

- **The URL changes every time cloudflared restarts**, including every box restart. Re-share it after each `ops/box-up.sh`.
- Cloudflare offers trycloudflare for testing only, with no uptime guarantee.

**Named tunnel (stable hostname; free Cloudflare account).** For example, `bus.aarondutta.com`. All of this is free:

1. Create a free Cloudflare account. Add the domain (e.g. `aarondutta.com`) on the Free plan.
2. At the registrar, change the domain's nameservers to the two Cloudflare shows. Moving DNS to Cloudflare is free; the registration stays where it is. Wait until Cloudflare says the domain is active.
3. On the box, run the steps below. `login` opens a browser link and saves `~/.cloudflared/cert.pem`; `create` saves the tunnel credentials JSON there too. Keep both out of the repo.

   ```sh
   cloudflared tunnel login
   cloudflared tunnel create grt
   cloudflared tunnel route dns grt bus.aarondutta.com    # creates the CNAME in Cloudflare DNS
   cat > ~/.cloudflared/config.yml <<'YML'
   tunnel: grt
   credentials-file: /home/box/.cloudflared/<TUNNEL-ID>.json
   ingress:
     - hostname: bus.aarondutta.com
       service: http://127.0.0.1:8080
     - service: http_status:404
   YML
   ```

4. In `.env`, set `GRT_TUNNEL=named` and `GRT_TUNNEL_NAME=grt`. Then run `ops/box-down.sh && ops/box-up.sh`.

   **Token alternative:** create the tunnel in the Cloudflare dashboard (Zero Trust → Networks → Tunnels). Add a public hostname pointing to `http://127.0.0.1:8080`, copy the token into `.env` as `TUNNEL_TOKEN=...`, and set `GRT_TUNNEL=named`.

5. Check with `ops/smoke.sh https://bus.aarondutta.com`.

## 5. Verification checklist

Run `ops/smoke.sh` (it defaults to the quick-tunnel URL) or `ops/smoke.sh <base-url>`. Exit code 0 means all of its checks passed.

- [ ] **Containers:** `ops/box-status.sh` shows redis, timescale, recorder, api, and proxy as `healthy`, and poller, processor, static-refresh, and watchdog as `Up`.
- [ ] **Heartbeat fresh, and stays fresh for hours:** `smoke.sh` reports `heartbeat.ok: true`. That means the age is ≤ 120 s **and** the last cycle fetched at least one feed (`last_cycle.ok` > 0; the recorder writes a heartbeat even when every fetch fails). Re-check over several hours, and check that new files keep appearing: `find /workspace/grt-archive/rt -mmin -5 -type f | wc -l`.
- [ ] **Expiry check:** `static.bus_static.service_end` is `"2027-01-03"` (or later, once GRT publishes the next zip). The watchdog pages 7 days before the end, about 27 Dec.
- [ ] **Test alert** (once `GRT_ALERT_WEBHOOK` is set): `ops/smoke.sh <base-url> --test-alert` reports `test_alert.delivered: true`, and a `[TEST] grt deploy check` message appears in the channel.
- [ ] **API over HTTPS:** `<base-url>/api/health` returns `"database": true`. `"status": "ok"` means the feeds are fresh.
- [ ] **UW page:** `<base-url>/` returns HTTP 200, the bundle contains the disclaimer (`smoke.sh` checks this), and the page works on a phone.
- [ ] **Backups:** after the first run, `ls /workspace/grt-backups/db` shows a `.dump`. `ops/backup.sh` runs it now.
- [ ] **Compression jobs:** `sudo docker compose -f docker-compose.prod.yml exec timescale psql -U grt -d grt -c "SELECT hypertable_name FROM timescaledb_information.jobs WHERE proc_name = 'policy_compression';"` lists three hypertables.

## 6. Fill the database from the archive (backfill)

The live poller only streams files fetched after `GRT_POLLER_SINCE_MS`. Older archived files are loaded with the repo's backfill. The processor's inserts are idempotent upserts, so re-running is safe. Long runs belong in `tmux`.

```sh
cd /workspace/code/grt-deploy && set -a && . ./.env && set +a
C="sudo docker compose -f docker-compose.prod.yml run --rm -T -v /workspace/grt-run/backfill:/backfill"
$C processor processor.backfill manifest --archive /archive --until-ms "$GRT_POLLER_SINCE_MS" --out /backfill/manifest.csv
$C processor processor.backfill run --manifest /backfill/manifest.csv --day 2026-12-06   # one UTC day; repeat --day, or omit it for all days
```

**Other archives (the Mac, grokbot):** copy each into its own directory under `/workspace/grt-import/<name>` with `rsync -a --ignore-existing --exclude heartbeat.json --exclude '.*'`. Never copy into `/workspace/grt-archive`. Then add `-v /workspace/grt-import:/import:ro` to `$C` and run these, in this order:

1. `ingest.static_refresh --archive /import/<name>`, once per archive.
2. `processor.backfill manifest --archive /archive --archive /import/mac ...`

## 7. Backups and restore

`ops/backup-loop.sh` runs `ops/backup.sh` once a day after `GRT_BACKUP_AT` (default 04:30). If the box was asleep at that time, the backup runs shortly after it wakes up. Each run does three things:

- writes `pg_dump -Fc` to `/workspace/grt-backups/db/grt-<UTC time>.dump` and keeps dumps for 14 days (`GRT_BACKUP_KEEP_DAYS`);
- mirrors the archive into `/workspace/grt-backups/archive` with `rsync --ignore-existing`, so it never overwrites and never prunes;
- if `GRT_BACKUP_REMOTE` is set, also pushes off the box.

Backups on the same disk don't survive losing the disk, so copy them elsewhere now and then. For example, from the Mac: `rsync -a --ignore-existing box:/workspace/grt-backups/ ~/grt-backups/`.

**Alternative without the loop:** set `GRT_BACKUP_LOOP=0` and use cron (`sudo apt-get install -y cron`, start it with `sudo cron`, then add `30 4 * * * cd /workspace/code/grt-deploy && ops/backup.sh >> /workspace/grt-run/backup.log 2>&1` with `crontab -e`). Without systemd, cron also has to be restarted after every box restart.

**Restore the database:**

```sh
cd /workspace/code/grt-deploy && D="sudo docker compose -f docker-compose.prod.yml"
$D stop poller processor static-refresh watchdog api
$D exec -T timescale psql -U grt -d postgres -c "DROP DATABASE IF EXISTS grt_restore;" -c "CREATE DATABASE grt_restore;"
$D exec -T timescale psql -U grt -d grt_restore -c "CREATE EXTENSION IF NOT EXISTS timescaledb;" -c "SELECT timescaledb_pre_restore();"
$D exec -T timescale pg_restore -U grt -d grt_restore --no-owner < /workspace/grt-backups/db/grt-<stamp>.dump
$D exec -T timescale psql -U grt -d grt_restore -c "SELECT timescaledb_post_restore();"
# Check row counts, set GRT_DB=grt_restore in .env, then:
ops/box-up.sh
```

**Restore the archive:** `rsync -a --ignore-existing /workspace/grt-backups/archive/ /workspace/grt-archive/`. This only adds files that are missing. If the database is lost entirely, the archive alone rebuilds it with §6.

## 8. Updates and rollback

**Update:**

```sh
cd /workspace/code/grt-deploy && git pull && ops/box-up.sh
```

It rebuilds and restarts only what changed. A recorder restart leaves a gap of a few seconds. New migrations don't run on an existing database volume; apply them by hand:

```sh
sudo docker compose -f docker-compose.prod.yml exec -T timescale psql -U grt -d grt -v ON_ERROR_STOP=1 < db/migrations/<file>.sql
```

**Rollback:**

```sh
git log --oneline -5
git checkout <good-sha>
ops/box-up.sh && ops/smoke.sh
```

- A rollback never touches the archive.
- Migrations only go forward. To undo compression, run `SELECT remove_compression_policy('<table>');` and then `SELECT decompress_chunk(c, true) FROM show_chunks('<table>') c;`. For anything worse, restore a dump (§7).
- **Back to the old recorder only:** `ops/box-down.sh`, confirm `pgrep -af recorder.recorder` is empty, then start `/workspace/grt-recorder/run.sh` the way it was started before. Never run both.

## 9. Limitations (honest)

- **Best-effort uptime.** When the box sleeps or restarts, the site is down, the recorder stops, and the archive has a gap. Nothing restarts the stack until someone runs `ops/box-up.sh`. The 6 Dec restart is an example: the old recorder's last cycle was 11:46 EST, and the stack's recorder took over at 18:04 EST.
- **Quick-tunnel URLs change on every restart**, and trycloudflare is meant for testing, with no uptime guarantee. Use a named tunnel (§4) for anything you post publicly.
- **Observed 6 Dec, 18:05 EST:** cloudflared got a quick-tunnel URL, but couldn't connect to Cloudflare's edge from this box. QUIC timed out, and HTTP/2 to the edge on port 7844 ended with `TLS handshake with edge error: EOF`. The edge address resolved to 198.18.0.1, so this VM's outbound network filter seems to block the tunnel. The public URL returned HTTP 530, while every local check through `http://127.0.0.1:8080` passed. The tunnel loop keeps retrying. If the block stays, the tunnel can't work from this box, whatever the configuration.
- Backups sit on the same disk unless they are copied off (§7).
- **Tests on this box:** never point `GRT_TEST_REDIS_URL` at the stack's Redis. The fixture flushes the database in the URL, and `test_processor_waits_out_an_idle_stream` always uses database 0, the live streams. Use a throwaway Redis instead: `sudo docker run -d --rm --network host --name grt-test-redis redis:7.4-alpine redis-server --port 6390 --bind 127.0.0.1` and `GRT_TEST_REDIS_URL=redis://127.0.0.1:6390/0`. `GRT_TEST_PG_DSN` may point at the stack's server (`dbname=postgres`), because each test creates and drops its own database.
