#!/usr/bin/env bash
# Runs ops/backup.sh once a day after GRT_BACKUP_AT (default 04:30, box local time). Used instead
# of cron or systemd, which this box doesn't have; ops/box-up.sh starts it. If the box was asleep
# at that time, the backup runs soon after it wakes (the loop re-checks every 10 minutes).
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

at=${GRT_BACKUP_AT:-04:30}
stamp="$RUN_DIR/backup.last"
log "backup loop: daily after $at (last run: $(cat "$stamp" 2>/dev/null || echo never))"
while true; do
  today=$(date +%F)
  now=$(date +%H:%M)
  if [[ ! $now < $at ]] && [[ $(cat "$stamp" 2>/dev/null) != "$today" ]]; then
    if "$REPO/ops/backup.sh"; then echo "$today" >"$stamp"; else log "backup failed; retrying in 10 min"; fi
  fi
  sleep 600
done
