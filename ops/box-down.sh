#!/usr/bin/env bash
# Stop the tunnel, the backup loop, caffeinate and the stack. Containers are stopped; volumes and
# the archive are kept. The launchd recorder on macOS is never touched.
#   ops/box-down.sh            # Docker keeps running
#   ops/box-down.sh --docker   # also stop dockerd (Linux) or quit Docker Desktop (macOS)
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

for name in tunnel backup caffeinate; do stop_pidfile "$name"; done
for pid in $(pids_matching "^$CLOUDFLARED tunnel"); do kill "$pid" && log "stopped cloudflared (pid $pid)"; done
if dockerd_up; then
  "${COMPOSE[@]}" --profile recorder --profile monitoring stop
  log "stack stopped (data kept)"
  if [[ ${1:-} == --docker ]]; then
    if [[ $OS == Darwin ]]; then
      osascript -e 'quit app "Docker"' && log "Docker Desktop quit"
    else
      sudo -n pkill -x dockerd && log "dockerd stopped"
    fi
  fi
fi
