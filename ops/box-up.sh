#!/usr/bin/env bash
# One command to (re)start the stack on this host, e.g. after the Mac wakes up or a box restart:
#   ops/box-up.sh
# Idempotent: parts already running are left alone. Works on macOS (Docker Desktop; the public
# host) and on the Linux box (dockerd by hand; backup recorder). Steps: start Docker, check that
# exactly one recorder writes the archive, start the compose stack, then the Cloudflare tunnel
# (GRT_TUNNEL=quick|named|off), the daily backup loop and, on macOS on AC power, caffeinate
# (GRT_CAFFEINATE=1). See docs/deploy.md.
set -euo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

: "${POSTGRES_PASSWORD:?Create .env first: ops/init-env.sh (docs/deploy.md)}"
: "${POSTGRES_USER:?Set POSTGRES_USER in .env}" "${POSTGRES_DB:?Set POSTGRES_DB in .env}"
if [[ -z ${GRT_POLLER_SINCE_MS:-} ]]; then
  log "GRT_POLLER_SINCE_MS is empty: the poller would stream the whole archive. Run ops/init-env.sh or set it to $(now_ms)."
  exit 1
fi

# 1. Docker.
ensure_docker

# 2. Exactly one recorder may write the archive.
others=$(foreign_recorders)
if [[ $RUN_RECORDER == 1 ]]; then
  if [[ -n $others ]]; then
    log "REFUSING TO START: another recorder is running (pids: $(echo "$others" | paste -sd' ' -))."
    log "Stop it first (launchd: launchctl bootout gui/$(id -u)/local.grt.recorder; Linux: the old run.sh loop),"
    log "or set GRT_RUN_RECORDER=0 to keep it and run the stack without its own recorder."
    exit 1
  fi
else
  if stack_recorder_running; then
    log "GRT_RUN_RECORDER=0: stopping the stack's recorder container"
    "${COMPOSE[@]}" --profile recorder stop recorder
  fi
  age=$(heartbeat_age)
  if [[ $age == "?" || $age -gt 120 ]]; then
    log "WARNING: nothing is writing $ARCHIVE (heartbeat age: $age s). The stack only reads it."
    [[ $OS == Darwin ]] && log "Start the launchd recorder: (cd <repo> && ops/install-recorder.sh), or set GRT_RUN_RECORDER=1."
  else
    log "archive writer: external recorder (heartbeat ${age} s old) $(launchd_recorder_state)"
  fi
fi

# 3. Web build served at / (the UW page).
if [[ ! -f $WEB_DIST/index.html ]]; then
  log "no web build at $WEB_DIST: run ops/build-web.sh (builds the UW page from origin/feat/uw-page)"
  exit 1
fi

# 4. The stack. Containers come back with their volumes; the archive is never written here
#    unless the recorder profile is on.
mkdir -p "$ARCHIVE"
log "compose project: $COMPOSE_PROJECT_NAME (database volume ${COMPOSE_PROJECT_NAME}_timescale-data)"

# An existing database volume must accept .env's password. If it doesn't, it belongs to another
# stack or an older .env: stop here instead of letting the workers crash-loop on it. Only with
# bridge networking (macOS): on the Linux box everything connects over 127.0.0.1, which the
# image trusts, so the password is never checked there.
db_volume="${COMPOSE_PROJECT_NAME}_timescale-data"
if [[ $OS == Darwin ]] && volume_exists "$db_volume"; then
  "${COMPOSE[@]}" up -d timescale
  ready=0
  for _ in $(seq 60); do
    if "${COMPOSE[@]}" exec -T timescale pg_isready -q -h 127.0.0.1 2>/dev/null; then ready=1; break; fi
    sleep 2
  done
  if ((!ready)); then
    log "TimescaleDB (volume $db_volume) did not become ready within 2 minutes; see: ${COMPOSE[*]} logs timescale"
    exit 1
  fi
  if ! db_login_ok; then
    "${COMPOSE[@]}" stop timescale >/dev/null 2>&1 || true
    log "STOPPING: the existing database volume $db_volume rejects user '${POSTGRES_USER}' with the"
    log "POSTGRES_PASSWORD in .env (or has no database '${GRT_DB:-$POSTGRES_DB}')."
    log "Most likely the volume belongs to another stack (e.g. the dev stack) or was created with an"
    log "older .env. Nothing was changed. Put the password that created this volume back in .env, or"
    log "use another project name (GRT_COMPOSE_PROJECT in .env). Do NOT delete the volume to 'fix' it"
    log "(no 'docker compose down -v'): it holds the database."
    exit 1
  fi
  log "database volume $db_volume accepts the configured login"
fi
"${COMPOSE[@]}" up -d --build --remove-orphans
log "stack up; local proxy on http://127.0.0.1:$HTTP_PORT"

# 5. Tunnel (outbound only; no inbound ports are opened).
case ${GRT_TUNNEL:-quick} in
  off) log "GRT_TUNNEL=off: no tunnel" ;;
  quick | named)
    if pid_alive "$RUN_DIR/tunnel.pid"; then
      log "tunnel loop already running (pid $(cat "$RUN_DIR/tunnel.pid"))"
    else
      if [[ ! -x $CLOUDFLARED ]]; then
        log "cloudflared not found: macOS: brew install cloudflared; Linux: docs/deploy.md"
        exit 1
      fi
      date '+%s' >"$RUN_DIR/tunnel.started"
      detach "$RUN_DIR/tunnel-loop.log" "$REPO/ops/box-tunnel.sh" >"$RUN_DIR/tunnel.pid"
      log "tunnel loop started (pid $(cat "$RUN_DIR/tunnel.pid"), cloudflared log $RUN_DIR/tunnel.log)"
    fi
    ;;
  *) log "unknown GRT_TUNNEL=$GRT_TUNNEL: use quick, named or off"; exit 1 ;;
esac

# 6. Daily backups (no cron or systemd assumed).
if [[ ${GRT_BACKUP_LOOP:-1} == 1 ]] && ! pid_alive "$RUN_DIR/backup.pid"; then
  detach "$RUN_DIR/backup.log" "$REPO/ops/backup-loop.sh" >"$RUN_DIR/backup.pid"
  log "backup loop started (pid $(cat "$RUN_DIR/backup.pid"), log $RUN_DIR/backup.log)"
fi

# 7. macOS: optionally keep the Mac awake while on AC power (closing the lid still sleeps it).
if [[ $OS == Darwin && ${GRT_CAFFEINATE:-0} == 1 ]] && ! pid_alive "$RUN_DIR/caffeinate.pid"; then
  if pmset -g batt | grep -q "AC Power"; then
    detach /dev/null caffeinate -i -s >"$RUN_DIR/caffeinate.pid"
    log "caffeinate -i -s started (pid $(cat "$RUN_DIR/caffeinate.pid")); the Mac stays awake while on AC power"
  else
    log "on battery: not starting caffeinate (the Mac will sleep normally; run ops/box-up.sh again on AC)"
  fi
fi

# 8. Wait for a fresh heartbeat (own recorder) and the tunnel's first result, then show status.
if [[ $RUN_RECORDER == 1 ]]; then
  for _ in $(seq 60); do
    age=$(heartbeat_age)
    [[ $age != "?" && $age -le 60 ]] && break
    sleep 2
  done
fi
if [[ ${GRT_TUNNEL:-quick} != off ]]; then
  log "waiting up to 90 s for the tunnel to connect..."
  for _ in $(seq 90); do
    [[ -f $STATUS_FILE && $STATUS_FILE -nt $RUN_DIR/tunnel.started ]] && break
    sleep 1
  done
fi
exec "$REPO/ops/box-status.sh"
