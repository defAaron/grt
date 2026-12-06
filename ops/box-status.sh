#!/usr/bin/env bash
# What is running: dockerd, containers, tunnel and its URL, backup loop, recorder heartbeat.
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

if dockerd_up; then
  echo "dockerd: running (pid $(pgrep -xo dockerd))"
  "${COMPOSE[@]}" ps --format 'table {{.Service}}\t{{.Status}}'
else
  echo "dockerd: NOT running (run ops/box-up.sh)"
fi
for name in tunnel backup; do
  if pid_alive "$RUN_DIR/$name.pid"; then
    echo "$name loop: running (pid $(cat "$RUN_DIR/$name.pid"))"
  else
    echo "$name loop: not running"
  fi
done
echo "cloudflared: $(pgrep -af "^$CLOUDFLARED tunnel" || echo 'not running')"
if [[ ${GRT_TUNNEL:-quick} == quick ]]; then
  echo "public URL: $(cat "$URL_FILE" 2>/dev/null || echo '(none yet)') (quick tunnel: changes on every restart)"
fi
echo "local proxy: http://127.0.0.1:$HTTP_PORT"
echo "heartbeat: $(heartbeat_age) s old ($ARCHIVE/heartbeat.json; the watchdog limit is 120 s)"
others=$(foreign_recorders)
if [[ -n $others ]]; then echo "WARNING: recorder processes outside the stack: $(echo "$others" | paste -sd' ')"; fi
exit 0
