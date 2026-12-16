#!/usr/bin/env bash
# What is running: Docker, containers, the archive writer, tunnel state and URL, backup loop.
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

echo "host: $OS ($(uname -m)); repo $REPO; state $RUN_DIR; compose project $COMPOSE_PROJECT_NAME"
if dockerd_up; then
  echo "docker: running"
  "${COMPOSE[@]}" --profile recorder --profile monitoring ps --format 'table {{.Service}}\t{{.Status}}'
else
  echo "docker: NOT running (run ops/box-up.sh)"
fi
for name in tunnel backup caffeinate; do
  if pid_alive "$RUN_DIR/$name.pid"; then echo "$name: running (pid $(cat "$RUN_DIR/$name.pid"))"
  else echo "$name: not running"; fi
done
echo "cloudflared pids: $(pids_matching "^$CLOUDFLARED tunnel" | paste -sd' ' -)"
echo "tunnel: $(cat "$STATUS_FILE" 2>/dev/null || echo '(no attempt yet)')"
if [[ ${GRT_TUNNEL:-quick} == quick ]]; then
  echo "public URL: $(cat "$URL_FILE" 2>/dev/null || echo '(none: tunnel not connected)')"
fi
echo "local proxy: http://127.0.0.1:$HTTP_PORT"
echo "archive: $ARCHIVE; heartbeat $(heartbeat_age) s old, last cycle ok=$(heartbeat_ok_count) (watchdog limit 120 s)"
if [[ $RUN_RECORDER == 1 ]]; then
  echo "archive writer: the stack's recorder container (GRT_RUN_RECORDER=1)"
  others=$(foreign_recorders)
  [[ -n $others ]] && echo "WARNING: other recorder processes are running: $(echo "$others" | paste -sd' ' -)"
else
  echo "archive writer: external (GRT_RUN_RECORDER=0) $(launchd_recorder_state)"
  stack_recorder_running && echo "WARNING: the stack's recorder container is running too"
fi
exit 0
