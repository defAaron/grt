# Deploy runbook (Stage 5a)

How to run the full pipeline on one Ubuntu 22.04 or 24.04 VPS: the recorder, poller, processor, static refresh, watchdog (static expiry and freshness alerts), API, and the web page behind Caddy with automatic TLS. Nothing here has been run on a real host yet. The host, region, and domain are still Aaron's choice.

Once this host has been healthy for several hours, **its recorder is the primary archive**. grokbot and the Mac stay best-effort backups. Don't stop them until the checklist in §7 passes.

| File | What it does |
| --- | --- |
| `docker-compose.prod.yml` | The whole stack. Only Caddy publishes ports (80/443). |
| `Dockerfile.ingest` | Python image for the recorder, workers, and API |
| `Dockerfile.web`, `ops/caddy/Caddyfile` | Builds `web/` and serves it with Caddy. `/api/*` is proxied to the API. |
| `.env.example` | Every setting. Copy it to `.env` on the host (gitignored, `chmod 600`). |
| `db/migrations/0004_compression.sql` | Timescale compression for chunks older than 14 days |
| `ops/backup.sh`, `ops/systemd/grt-backup.*` | Daily database dump and archive mirror |
| `ops/smoke.sh` | Post-deploy checks: heartbeat, schedule end dates, test page, HTTPS |
| `python -m quality.status` | The heartbeat, expiry, and test-alert check that `smoke.sh` runs |

Commands assume `POSTGRES_USER=grt` and `POSTGRES_DB=grt`, as in `.env.example`. Paths on the host: the repo is at `/srv/grt/app`, the live archive at `/srv/grt/archive`, backups at `/srv/grt/backups`, and imported archives at `/srv/grt/import`.

## 1. Before you start (Aaron decides)

- **VPS:** pick a provider and a region near Ontario (for example Toronto or Montréal). Size the disk from what you have now: run `du -sh ~/grt-archive` on the Mac, and check the database size with `SELECT pg_size_pretty(pg_database_size('grt_backfill'));`. Then allow room for the archive to keep growing and for daily dumps. Start with at least 2 vCPU and 4 GB RAM. Resize if `docker stats` shows pressure.
- **Domain:** a hostname you control, for example `bus.<your-domain>`.
- **Webhook:** a Discord or Slack incoming-webhook URL for `GRT_ALERT_WEBHOOK`. Keep it only in the host's `.env`.
- **Off-host backups (recommended):** an SSH-reachable rsync target for `GRT_BACKUP_REMOTE`, or the provider's volume snapshots. Without either, backups sit on the same disk as the data.

## 2. Fresh VPS

As root (or with sudo) on the new host:

```sh
apt-get update && apt-get -y upgrade
apt-get install -y ca-certificates curl git rsync ufw
timedatectl set-timezone America/Toronto        # logs and the backup timer read naturally

# Non-root deploy user with your SSH key
adduser --disabled-password --gecos "" deploy
usermod -aG sudo deploy
rsync --archive --chown=deploy:deploy ~/.ssh /home/deploy

# Docker Engine + Compose plugin (Docker's apt repository)
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
usermod -aG docker deploy
```

Check: `docker compose version` prints v2.x.

## 3. Firewall

```sh
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp       # ACME HTTP challenge and redirect to HTTPS
ufw allow 443/tcp
ufw allow 443/udp      # HTTP/3
ufw enable
ufw status verbose
```

Docker-published ports bypass ufw, so the compose file publishes only Caddy's 80 and 443. Redis, TimescaleDB, and the API have no host ports. If you also turn on the provider's cloud firewall, open the same ports there.

## 4. DNS

At your DNS provider, add an **A record** for `GRT_DOMAIN` pointing at the VPS's public IPv4. Add an AAAA record only if the VPS has IPv6 and port 443 is reachable over it. Wait until it resolves:

```sh
dig +short A bus.example.com     # must print the VPS IP before the first start
```

Caddy requests the Let's Encrypt certificate on first start. If DNS isn't ready, Caddy keeps retrying, but repeated failures can hit rate limits, so check DNS first.

## 5. Code, settings, and directories

As `deploy`:

```sh
sudo mkdir -p /srv/grt/{app,archive,backups,import}
sudo chown -R deploy:deploy /srv/grt
# Private repo: use a read-only deploy key or `gh auth login` on the host.
git clone git@github.com:defAaron/grt.git /srv/grt/app
cd /srv/grt/app
cp .env.example .env && chmod 600 .env
openssl rand -base64 32        # paste as POSTGRES_PASSWORD
nano .env                      # POSTGRES_PASSWORD, GRT_DOMAIN, GRT_ALERT_WEBHOOK, GRT_POLLER_SINCE_MS (below)
docker compose -f docker-compose.prod.yml config -q && echo config ok
```

Set `GRT_POLLER_SINCE_MS` to the current time in milliseconds (`date +%s%3N`), so the live poller only streams new files. Older files are loaded by the backfill in §8, not through Redis.

## 6. First start

```sh
cd /srv/grt/app
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps          # wait for redis/timescale/recorder/api/caddy to be "healthy"
docker compose -f docker-compose.prod.yml logs -f --tail=50 recorder caddy
```

- TimescaleDB applies `db/migrations/*.sql`, including compression, **only on its first start with an empty volume**.
- The recorder fetches both static zips on its first cycle. `static-refresh` exits with an error and is restarted until a zip exists, then loads it and repeats daily. To load immediately after the first recorder cycle: `docker compose -f docker-compose.prod.yml restart static-refresh`.

## 7. Verification checklist

Run `ops/smoke.sh` (exit code 0 means every check below that it covers passed). Record when each item passes.

- [ ] **All containers up:** `docker compose -f docker-compose.prod.yml ps` shows redis, timescale, recorder, api, and caddy as `healthy`, and poller, processor, static-refresh, and watchdog as `running` (these have no healthcheck; the watchdog pages if their output goes stale).
- [ ] **Heartbeat stays fresh for hours:** `ops/smoke.sh` reports `heartbeat.ok: true` (age ≤ 120 s). Re-run it over several hours, for example `while sleep 1800; do date; ops/smoke.sh >/dev/null && echo ok || echo FAIL; done`. Also check that `find /srv/grt/archive/rt -newermt '-5 min' | wc -l` keeps growing. The recorder container must never be `unhealthy`.
- [ ] **Expiry check shows 3 Jan 2027:** `ops/smoke.sh` reports `static.bus_static.service_end: "2027-01-03"` (once the zip GRT published on 30 Nov is loaded, or a later one). It becomes `ok: false`, and the watchdog pages, 7 days before the end, about 27 Dec.
- [ ] **Test alert reaches the webhook:** `ops/smoke.sh --test-alert` reports `test_alert.delivered: true`, and a `[TEST] grt deploy check` message appears in the Discord or Slack channel.
- [ ] **API answers over HTTPS:** `curl -fsS https://$GRT_DOMAIN/api/health` returns JSON with `"database": true`. `"status": "ok"` once fresh snapshots have been processed (`degraded` means stale feeds). The certificate is valid (`curl` without `-k` succeeds).
- [ ] **Web page:** `https://$GRT_DOMAIN/` loads on a phone and shows the unofficial-project disclaimer and attribution.
- [ ] **Backups:** after §9, `systemctl list-timers grt-backup.timer` shows a next run, and a manual run writes a `.dump`.
- [ ] **Compression policy:** `docker compose -f docker-compose.prod.yml exec timescale psql -U grt -d grt -c "SELECT hypertable_name, schedule_interval, config FROM timescaledb_information.jobs WHERE proc_name = 'policy_compression';"` lists three hypertables with `compress_after` 14 days.

Only after the heartbeat has stayed fresh for several hours, the host becomes the primary archive. Keep the Mac and grokbot recorders running anyway as backups.

## 8. Copy the existing archive from the Mac and grokbot

Archives are immutable and must never be overwritten. Copy each source into **its own directory** under `/srv/grt/import`, never into the live `/srv/grt/archive` (the host recorder owns that):

```sh
# From the Mac
rsync -a --ignore-existing --exclude heartbeat.json --exclude '.*' ~/grt-archive/ deploy@HOST:/srv/grt/import/mac/
# From grokbot
rsync -a --ignore-existing --exclude heartbeat.json --exclude '.*' /workspace/grt-archive/ deploy@HOST:/srv/grt/import/grokbot/
```

`--ignore-existing` makes re-runs safe and never overwrites a file. Re-run both after the host has been live a while, to pick up files the backups recorded meanwhile.

Then backfill the database from all three archives, the host's first (the same procedure as the Stage 2 backfill in `processor/backfill.py`). Load each archive's schedules first:

```sh
cd /srv/grt/app && set -a && . ./.env && set +a
C="docker compose -f docker-compose.prod.yml run --rm -v /srv/grt/import:/import:ro -v /srv/grt/backups/backfill:/backfill"
$C static-refresh ingest.static_refresh --archive /import/mac
$C static-refresh ingest.static_refresh --archive /import/grokbot
$C processor processor.backfill manifest --archive /archive --archive /import/mac --archive /import/grokbot \
   --until-ms "$GRT_POLLER_SINCE_MS" --out /backfill/manifest.csv
$C processor processor.backfill run --manifest /backfill/manifest.csv
```

`--until-ms` stops the backfill where the live poller starts, so the two don't overlap. (Overlap would be harmless, because inserts are idempotent upserts, but it wastes time.) The backfill is long-running. Run it in `tmux`. It isn't needed for the launch; the live page only needs live data.

## 9. Backups

```sh
sudo cp ops/systemd/grt-backup.service ops/systemd/grt-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now grt-backup.timer
sudo systemctl start grt-backup.service && journalctl -u grt-backup.service -n 20   # first run now
```

Each day at 04:30 Toronto time, `ops/backup.sh` does three things:

- writes `pg_dump -Fc` to `/srv/grt/backups/db/grt-<UTC time>.dump` and deletes dumps older than `GRT_BACKUP_KEEP_DAYS` (default 14);
- mirrors the archive into `/srv/grt/backups/archive` with `rsync --ignore-existing`, so the mirror only gains files and is never pruned or overwritten;
- if `GRT_BACKUP_REMOTE` is set, pushes both off the host.

The service runs as root, so `docker` works without group membership.

**Restore the database** into a fresh stack. Stop the writers first so nothing writes during the restore:

```sh
docker compose -f docker-compose.prod.yml stop poller processor static-refresh watchdog api
docker compose -f docker-compose.prod.yml exec -T timescale psql -U grt -d postgres -c "DROP DATABASE IF EXISTS grt_restore;" -c "CREATE DATABASE grt_restore;"
docker compose -f docker-compose.prod.yml exec -T timescale psql -U grt -d grt_restore -c "CREATE EXTENSION IF NOT EXISTS timescaledb;" -c "SELECT timescaledb_pre_restore();"
docker compose -f docker-compose.prod.yml exec -T timescale pg_restore -U grt -d grt_restore --no-owner < /srv/grt/backups/db/grt-<stamp>.dump
docker compose -f docker-compose.prod.yml exec -T timescale psql -U grt -d grt_restore -c "SELECT timescaledb_post_restore();"
# Check row counts, then set GRT_DB=grt_restore in .env and start the writers again:
docker compose -f docker-compose.prod.yml up -d
```

**Restore the archive:** `rsync -a --ignore-existing /srv/grt/backups/archive/ /srv/grt/archive/`. This only adds missing files and never overwrites. If the database is lost entirely, the archive alone can rebuild it with the §8 backfill.

## 10. Updates and rollback

**Update:** `cd /srv/grt/app && git pull && docker compose -f docker-compose.prod.yml up -d --build`. Only containers whose image or config changed restart. A recorder restart leaves a gap of a few seconds; the Mac or grokbot backup covers it. New migrations don't run on an existing volume. Apply them by hand, as for 0002–0004: `docker compose -f docker-compose.prod.yml exec -T timescale psql -U grt -d grt -v ON_ERROR_STOP=1 < db/migrations/<file>.sql`.

**Rollback the code:**

```sh
cd /srv/grt/app
git log --oneline -5                       # find the last good commit
git checkout <good-sha>
docker compose -f docker-compose.prod.yml up -d --build
ops/smoke.sh
```

The archive is never touched by a rollback. Migrations only move forward. To undo compression, run `SELECT remove_compression_policy('<table>');` for each hypertable, then `SELECT decompress_chunk(c, true) FROM show_chunks('<table>') c;`. If the database is damaged, restore the latest dump (§9).

**Full rollback (host unusable):** `docker compose -f docker-compose.prod.yml down` (keep volumes; never add `-v`). The Mac and grokbot recorders are still recording. Point DNS elsewhere or take the page down until the host is fixed.
