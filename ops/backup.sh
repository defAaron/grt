#!/usr/bin/env bash
# Daily backup for the production host (docs/deploy.md). Run from the repo checkout:
#   ops/backup.sh                 # normally via ops/systemd/grt-backup.timer
#
# 1. Database: pg_dump (custom format) from the timescale container to
#    $GRT_BACKUP_DIR/db/grt-<UTC timestamp>.dump; dumps older than GRT_BACKUP_KEEP_DAYS are deleted.
# 2. Archive: rsync --ignore-existing into $GRT_BACKUP_DIR/archive. Archive files are immutable,
#    so the mirror only ever gains files: nothing in it is overwritten or pruned, and the live
#    archive is only read.
# 3. Optional: if GRT_BACKUP_REMOTE is set (rsync target over SSH), push both off the host.
# Settings come from the environment or .env next to docker-compose.prod.yml.
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

archive=${GRT_ARCHIVE_DIR:-/srv/grt/archive}
backups=${GRT_BACKUP_DIR:-/srv/grt/backups}
keep_days=${GRT_BACKUP_KEEP_DAYS:-14}
db=${GRT_DB:-${POSTGRES_DB:?Set POSTGRES_DB in .env}}
user=${POSTGRES_USER:?Set POSTGRES_USER in .env}
compose=(docker compose -f docker-compose.prod.yml)
stamp=$(date -u +%Y%m%dT%H%M%SZ)

mkdir -p "$backups/db" "$backups/archive"

dump="$backups/db/grt-$stamp.dump"
"${compose[@]}" exec -T timescale pg_dump -U "$user" -d "$db" -Fc >"$dump.partial"
mv "$dump.partial" "$dump"
echo "db: $dump ($(du -h "$dump" | cut -f1))"
find "$backups/db" -name 'grt-*.dump' -type f -mtime +"$keep_days" -print -delete
find "$backups/db" -name 'grt-*.dump.partial' -type f -mtime +1 -delete

# heartbeat.json is mutable by design and dot-files are recorder temp files; skip both.
rsync -a --ignore-existing --exclude 'heartbeat.json' --exclude '.*' "$archive/" "$backups/archive/"
echo "archive: mirrored $archive -> $backups/archive ($(du -sh "$backups/archive" | cut -f1))"

if [[ -n ${GRT_BACKUP_REMOTE:-} ]]; then
  rsync -a --ignore-existing "$backups/archive/" "$GRT_BACKUP_REMOTE/archive/"
  rsync -a --ignore-existing "$dump" "$GRT_BACKUP_REMOTE/db/"
  echo "remote: pushed to $GRT_BACKUP_REMOTE"
fi
