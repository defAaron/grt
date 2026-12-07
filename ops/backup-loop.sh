#!/usr/bin/env bash
# Runs ops/backup.sh once a day after GRT_BACKUP_AT (default 04:30, local time). Used instead of
# cron, systemd or launchd timers; ops/box-up.sh starts it. If the host was asleep at that time,
# the backup runs soon after it wakes (the loop re-checks every 10 minutes).
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

at=${GRT_BACKUP_AT:-04:30}
stamp="$RUN_DIR/backup.last"
nap=""
trap '[[ -n $nap ]] && kill "$nap" 2>/dev/null; exit 0' TERM INT HUP
log "backup loop: daily after $at (last run: $(cat "$stamp" 2>/dev/null || echo never))"
while true; do
  today=$(date +%Y-%m-%d)
  now=$(date +%H:%M)
  if [[ ! $now < $at ]] && [[ $(cat "$stamp" 2>/dev/null) != "$today" ]]; then
    if "$REPO/ops/backup.sh"; then echo "$today" >"$stamp"; else log "backup failed; retrying in 10 min"; fi
  fi
  sleep 600 &
  nap=$!
  wait "$nap"
done
