#!/usr/bin/env bash
# One command to (re)start everything on this box, e.g. after it restarts or wakes up:
#   ops/box-up.sh
# Idempotent: parts already running are left alone. Steps: start dockerd (there is no systemd
# here), refuse if another recorder writes the archive, start the compose stack, then start the
# Cloudflare tunnel (GRT_TUNNEL=quick|named|off) and the daily backup loop. See docs/deploy.md.
set -euo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

: "${POSTGRES_PASSWORD:?Create .env from .env.example first (docs/deploy.md §2)}"

# 1. Docker daemon (installed via apt; nothing restarts it after a box restart).
if [[ ! -x /usr/sbin/dockerd ]]; then
  log "docker missing; installing docker.io and docker-compose from apt"
  sudo -n apt-get update -qq
  sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io docker-compose
fi
if ! dockerd_up; then
  log "starting dockerd (data root $DOCKER_ROOT, log $RUN_DIR/dockerd.log)"
  sudo -n mkdir -p "$DOCKER_ROOT"
  # shellcheck disable=SC2024  # the log is written as this user, on purpose
  sudo -n setsid nohup /usr/sbin/dockerd --data-root "$DOCKER_ROOT" >>"$RUN_DIR/dockerd.log" 2>&1 </dev/null &
  for _ in $(seq 60); do dockerd_up && break; sleep 1; done
  dockerd_up || { log "dockerd did not start; see $RUN_DIR/dockerd.log"; exit 1; }
fi

# 2. Exactly one recorder may write the archive.
others=$(foreign_recorders)
if [[ -n $others ]]; then
  log "REFUSING TO START: another recorder is running (pids: $(echo "$others" | paste -sd' '))."
  log "Stop it first (e.g. the old /workspace/grt-recorder/run.sh loop): two recorders must never write $ARCHIVE."
  ps -o pid,args -p "$(echo "$others" | paste -sd,)" || true
  exit 1
fi

# 3. Web build served at / (the UW page). GRT_WEB_DIST may point at a build outside the repo.
WEB_DIST=${GRT_WEB_DIST:-$REPO/web/dist}
if [[ ! -f $WEB_DIST/index.html ]]; then
  log "no web build at $WEB_DIST: run (cd web && npm ci && npm run build), or set GRT_WEB_DIST"
  exit 1
fi

# 4. The stack. Containers come back with their volumes; the archive is append-only.
mkdir -p "$ARCHIVE"
export GRT_UID GRT_GID GRT_WEB_DIST
GRT_UID=$(id -u) GRT_GID=$(id -g) GRT_WEB_DIST=$WEB_DIST
"${COMPOSE[@]}" up -d --build --remove-orphans
log "stack up; local proxy on http://127.0.0.1:$HTTP_PORT"

# 5. Tunnel (outbound only; no inbound ports are opened).
case ${GRT_TUNNEL:-quick} in
  off) log "GRT_TUNNEL=off: no tunnel" ;;
  quick | named)
    if pid_alive "$RUN_DIR/tunnel.pid"; then
      log "tunnel loop already running (pid $(cat "$RUN_DIR/tunnel.pid"))"
    else
      setsid nohup "$REPO/ops/box-tunnel.sh" >>"$RUN_DIR/tunnel-loop.log" 2>&1 </dev/null &
      echo $! >"$RUN_DIR/tunnel.pid"
      log "tunnel loop started (pid $!, cloudflared log $RUN_DIR/tunnel.log)"
    fi
    ;;
  *) log "unknown GRT_TUNNEL=$GRT_TUNNEL: use quick, named or off"; exit 1 ;;
esac

# 6. Daily backups (no cron or systemd here).
if [[ ${GRT_BACKUP_LOOP:-1} == 1 ]] && ! pid_alive "$RUN_DIR/backup.pid"; then
  setsid nohup "$REPO/ops/backup-loop.sh" >>"$RUN_DIR/backup.log" 2>&1 </dev/null &
  echo $! >"$RUN_DIR/backup.pid"
  log "backup loop started (pid $!, log $RUN_DIR/backup.log)"
fi

# 7. Wait for a fresh heartbeat and (quick tunnel) the public URL, then show the status.
for _ in $(seq 60); do
  age=$(heartbeat_age)
  [[ $age != "?" && $age -le 60 ]] && break
  sleep 2
done
if [[ ${GRT_TUNNEL:-quick} == quick ]]; then
  for _ in $(seq 45); do
    [[ -s $URL_FILE && $URL_FILE -nt $RUN_DIR/tunnel.pid ]] && break
    sleep 1
  done
fi
exec "$REPO/ops/box-status.sh"
