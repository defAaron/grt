#!/usr/bin/env bash
# Stop the tunnel, the backup loop and the stack. Containers are stopped; volumes and the archive
# are kept.
#   ops/box-down.sh            # dockerd keeps running
#   ops/box-down.sh --dockerd  # also stop dockerd
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

for name in tunnel backup; do
  pidfile="${RUN_DIR:?}/${name:?}.pid"
  if pid_alive "$pidfile"; then
    pid=$(cat "$pidfile")
    kill -- -"$pid" 2>/dev/null || kill "$pid"   # setsid: the loop leads its own process group
    log "stopped $name loop (pid $pid)"
  fi
  rm -f -- "$pidfile"
done
if pkill -f "^$CLOUDFLARED tunnel" 2>/dev/null; then log "stopped cloudflared"; fi
if dockerd_up; then
  "${COMPOSE[@]}" stop
  log "stack stopped (data kept)"
  if [[ ${1:-} == --dockerd ]]; then
    sudo -n pkill -x dockerd && log "dockerd stopped"
  fi
fi
