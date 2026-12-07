#!/usr/bin/env bash
# Daily backup on the stack's host, macOS or Linux (docs/deploy.md). Normally run by ops/backup-loop.sh; by hand:
#   ops/backup.sh
#
# 1. Database: pg_dump (custom format) from the timescale container to
#    $GRT_BACKUP_DIR/db/grt-<UTC timestamp>.dump. Dumps older than GRT_BACKUP_KEEP_DAYS are deleted.
# 2. Archive: rsync --ignore-existing into $GRT_BACKUP_DIR/archive. Archive files are immutable,
#    so the mirror only ever gains files: nothing in it is overwritten or pruned, and the live
#    archive is only read.
# 3. Optional: if GRT_BACKUP_REMOTE is set (an rsync target over SSH), push both off the box.
# Settings come from the environment or .env (see .env.example).
set -euo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

backups=$BACKUP_DIR   # macOS ~/grt-backups, Linux /workspace/grt-backups (GRT_BACKUP_DIR)
keep_days=${GRT_BACKUP_KEEP_DAYS:-14}
db=${GRT_DB:-${POSTGRES_DB:?Set POSTGRES_DB in .env}}
user=${POSTGRES_USER:?Set POSTGRES_USER in .env}
stamp=$(date -u +%Y%m%dT%H%M%SZ)

mkdir -p "$backups/db" "$backups/archive"

dump="$backups/db/grt-$stamp.dump"
"${COMPOSE[@]}" exec -T timescale pg_dump -U "$user" -d "$db" -Fc >"$dump.partial"
mv "$dump.partial" "$dump"
log "db: $dump ($(du -h "$dump" | cut -f1))"
find "$backups/db" -name 'grt-*.dump' -type f -mtime +"$keep_days" -print -delete
find "$backups/db" -name 'grt-*.dump.partial' -type f -mtime +1 -delete

# heartbeat.json is mutable by design, and dot-files are recorder temp files: skip both.
rsync -a --ignore-existing --exclude 'heartbeat.json' --exclude '.*' "$ARCHIVE/" "$backups/archive/"
log "archive: mirrored $ARCHIVE -> $backups/archive ($(du -sh "$backups/archive" | cut -f1))"

if [[ -n ${GRT_BACKUP_REMOTE:-} ]]; then
  rsync -a --ignore-existing "$backups/archive/" "$GRT_BACKUP_REMOTE/archive/"
  rsync -a --ignore-existing "$dump" "$GRT_BACKUP_REMOTE/db/"
  log "remote: pushed to $GRT_BACKUP_REMOTE"
fi
