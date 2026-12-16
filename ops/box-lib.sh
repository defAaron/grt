# Shared helpers for ops/box-*.sh, ops/backup*.sh, ops/build-web.sh and ops/smoke.sh (sourced,
# not run). Hosts: macOS with Docker Desktop (the public host) and the Linux box (backup
# recorder, Docker started by hand, no systemd). Written for bash 3.2 (macOS /bin/bash): no
# associative arrays, no readarray, no GNU-only flags.
# shellcheck shell=bash disable=SC2034  # variables are used by the scripts that source this file

OS=$(uname -s)   # Darwin or Linux
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$REPO" || exit 1
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

if [[ $OS == Darwin ]]; then
  # Homebrew (Apple Silicon and Intel), keg-only node@22, Docker Desktop's CLI.
  PATH="/opt/homebrew/bin:/opt/homebrew/opt/node@22/bin:/usr/local/bin:/usr/local/opt/node@22/bin:$HOME/.docker/bin:$PATH"
  STATE=${GRT_STATE_DIR:-$HOME/grt-deploy-state}
  RUN_DIR=${GRT_RUN_DIR:-$STATE}
  ARCHIVE=${GRT_ARCHIVE_DIR:-$HOME/grt-archive}
  URL_FILE=${GRT_TUNNEL_URL_FILE:-$STATE/tunnel-url.txt}
  WEB_DIST=${GRT_WEB_DIST:-$STATE/web-dist}
  BACKUP_DIR=${GRT_BACKUP_DIR:-$HOME/grt-backups}
  # The launchd agent local.grt.recorder writes ~/grt-archive; the stack only reads it.
  RUN_RECORDER=${GRT_RUN_RECORDER:-0}
  # Prometheus + Grafana on 127.0.0.1 (docs/deploy.md, "Monitoring"); GRT_MONITORING=0 turns it off.
  MONITORING=${GRT_MONITORING:-1}
  # Not `grt`: that is the dev stack's project (docker-compose.yml), whose volumes hold the dev DB.
  PROJECT=${GRT_COMPOSE_PROJECT:-grt-prod}
  COMPOSE_FILES=(-f "$REPO/docker-compose.prod.yml")
else
  STATE=${GRT_STATE_DIR:-/workspace/grt-run}
  RUN_DIR=${GRT_RUN_DIR:-$STATE}
  ARCHIVE=${GRT_ARCHIVE_DIR:-/workspace/grt-archive}
  URL_FILE=${GRT_TUNNEL_URL_FILE:-/workspace/code/grt-tunnel-url.txt}
  WEB_DIST=${GRT_WEB_DIST:-$REPO/web/dist}
  BACKUP_DIR=${GRT_BACKUP_DIR:-/workspace/grt-backups}
  RUN_RECORDER=${GRT_RUN_RECORDER:-1}
  MONITORING=${GRT_MONITORING:-0} # backup box: opt in with GRT_MONITORING=1
  DOCKER_ROOT=${GRT_DOCKER_ROOT:-/workspace/grt-docker} # images and volumes (the DB) on /workspace
  # The box's prod stack has run as project `grt` since 6 Dec (volumes grt_timescale-data, ...);
  # keep that name so restarts reattach to the same volumes.
  PROJECT=${GRT_COMPOSE_PROJECT:-${COMPOSE_PROJECT_NAME:-grt}}
  COMPOSE_FILES=(-f "$REPO/docker-compose.prod.yml" -f "$REPO/docker-compose.linux.yml")
fi
HTTP_PORT=${GRT_HTTP_PORT:-8080}
STATUS_FILE="$RUN_DIR/tunnel-status.txt"
CLOUDFLARED=${GRT_CLOUDFLARED:-$(command -v cloudflared || echo "$HOME/.local/bin/cloudflared")}
mkdir -p "$RUN_DIR"

# docker-compose.prod.yml reads these.
GRT_UID=$(id -u)
GRT_GID=$(id -g)
GRT_ARCHIVE_DIR=$ARCHIVE
GRT_WEB_DIST=$WEB_DIST
export GRT_UID GRT_GID GRT_ARCHIVE_DIR GRT_WEB_DIST
# Compose project: decides container and volume names (<project>_timescale-data, ...). The env
# var beats the `name:` key in docker-compose.prod.yml.
COMPOSE_PROJECT_NAME=$PROJECT
export COMPOSE_PROJECT_NAME
if [[ $OS == Darwin && $PROJECT == grt ]]; then
  echo "Refusing compose project 'grt' on macOS: that is the dev stack (docker-compose.yml) and its" >&2
  echo "volumes hold the dev database. Unset GRT_COMPOSE_PROJECT (default grt-prod)." >&2
  exit 1
fi
# Compose profiles: `recorder` (the stack writes the archive) and `monitoring` (Prometheus + Grafana).
# Monitoring needs GRT_GRAFANA_ADMIN_PASSWORD (ops/init-env.sh adds one); without it, it stays off.
if [[ $MONITORING == 1 && -z ${GRT_GRAFANA_ADMIN_PASSWORD:-} ]]; then
  echo "monitoring off: GRT_GRAFANA_ADMIN_PASSWORD is empty in .env (run ops/init-env.sh to add one)" >&2
  MONITORING=0
fi
profiles=""
[[ $RUN_RECORDER == 1 ]] && profiles=recorder
[[ $MONITORING == 1 ]] && profiles=${profiles:+$profiles,}monitoring
if [[ -n $profiles ]]; then export COMPOSE_PROFILES=$profiles; else unset COMPOSE_PROFILES; fi

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

# docker without sudo when this user may use it (always on macOS); otherwise passwordless sudo.
# sudo resets the environment (env_reset), so pass through what compose reads: without this the
# project name and the recorder profile would be lost and the Linux box would get new volumes.
SUDO_KEEP=COMPOSE_PROJECT_NAME,COMPOSE_PROFILES,GRT_COMPOSE_PROJECT,GRT_UID,GRT_GID,GRT_ARCHIVE_DIR
SUDO_KEEP=$SUDO_KEEP,GRT_WEB_DIST,GRT_HTTP_PORT,GRT_POLLER_SINCE_MS,GRT_DB,GRT_ALERT_WEBHOOK
SUDO_KEEP=$SUDO_KEEP,GRT_HEALTHCHECK_URL,POSTGRES_USER,POSTGRES_PASSWORD,POSTGRES_DB,PGPASSWORD
SUDO_KEEP=$SUDO_KEEP,GRT_GRAFANA_ADMIN_PASSWORD
if docker info >/dev/null 2>&1 || [[ $OS == Darwin ]]; then
  DOCKER=(docker)
else
  DOCKER=(sudo -n "--preserve-env=$SUDO_KEEP" docker)
fi
COMPOSE=("${DOCKER[@]}" compose "${COMPOSE_FILES[@]}")

dockerd_up() { "${DOCKER[@]}" info >/dev/null 2>&1; }

# Start Docker if needed: Docker Desktop on macOS, dockerd by hand on the Linux box.
ensure_docker() {
  dockerd_up && return 0
  if [[ $OS == Darwin ]]; then
    log "starting Docker Desktop (open -a Docker)"
    open -a Docker || { log "Docker Desktop is not installed (free for personal use: https://www.docker.com/products/docker-desktop/)"; return 1; }
    for _ in $(seq 90); do dockerd_up && return 0; sleep 2; done
    log "Docker Desktop did not answer within 3 minutes; open it once by hand and accept its prompts"
    return 1
  fi
  if [[ ! -x /usr/sbin/dockerd ]]; then
    log "docker missing; installing docker.io and docker-compose from apt"
    sudo -n apt-get update -qq
    sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io docker-compose
  fi
  log "starting dockerd (data root $DOCKER_ROOT, log $RUN_DIR/dockerd.log)"
  sudo -n mkdir -p "$DOCKER_ROOT"
  # shellcheck disable=SC2024  # the log is written as this user, on purpose
  sudo -n setsid nohup /usr/sbin/dockerd --data-root "$DOCKER_ROOT" >>"$RUN_DIR/dockerd.log" 2>&1 </dev/null &
  for _ in $(seq 60); do dockerd_up && return 0; sleep 1; done
  log "dockerd did not start; see $RUN_DIR/dockerd.log"
  return 1
}

pid_alive() { [[ -f $1 ]] && kill -0 "$(cat "$1")" 2>/dev/null; }

# Run "$@" detached from this terminal, appending to log $1's file; print the pid.
detach() {
  local logfile=$1
  shift
  if command -v setsid >/dev/null 2>&1; then
    setsid nohup "$@" >>"$logfile" 2>&1 </dev/null &
  else
    nohup "$@" >>"$logfile" 2>&1 </dev/null &
  fi
  echo $!
}

# Stop a loop started with detach (its traps stop its children).
stop_pidfile() {
  local name=$1 pidfile pid
  pidfile="${RUN_DIR:?}/${name:?}.pid"
  if pid_alive "$pidfile"; then
    pid=$(cat "$pidfile")
    kill -- -"$pid" 2>/dev/null || kill "$pid" 2>/dev/null
    log "stopped $name (pid $pid)"
  fi
  rm -f -- "$pidfile"
}

# Pids of host processes whose command line matches the ERE $1 (anchored by the caller).
pids_matching() {
  ps -A -o pid= -o command= | awk -v re="$1" '{ pid = $1; $1 = ""; sub(/^ /, ""); if ($0 ~ re) print pid }'
}

RECORDER_RE='^[^ ]*python[0-9.]* +(-[^ ]+ +)*-m +recorder[.]recorder( |$)'
OLD_LOOP_RE='^[^ ]*bash +[^ ]*grt-recorder/run[.]sh'

# Host pids of recorder processes that are NOT the stack's recorder container: the launchd agent
# local.grt.recorder (macOS), the old /workspace/grt-recorder/run.sh loop (Linux), or any other
# python -m recorder.recorder. Container processes are invisible on macOS, visible on Linux.
foreign_recorders() {
  local ours="" cid pid
  cid=$("${COMPOSE[@]}" ps -q recorder 2>/dev/null || true)
  if [[ -n $cid ]]; then
    ours=$("${DOCKER[@]}" top "$cid" -eo pid 2>/dev/null | tail -n +2 | tr -s ' \n' ' ')
  fi
  for pid in $(pids_matching "$RECORDER_RE"; pids_matching "$OLD_LOOP_RE"); do
    case " $ours " in *" $pid "*) ;; *) echo "$pid" ;; esac
  done
}

stack_recorder_running() {
  [[ -n $("${COMPOSE[@]}" --profile recorder ps -q --status running recorder 2>/dev/null) ]]
}

launchd_recorder_state() {
  if [[ $OS == Darwin ]]; then
    launchctl print "gui/$(id -u)/local.grt.recorder" 2>/dev/null | awk '/^\tstate = |^\tpid = / { printf "%s ", $0 }' | tr -s '\t ' ' '
  fi
}

heartbeat_age() {
  python3 -c 'import json,sys,time; print(int(time.time()-json.load(open(sys.argv[1]))["unix_ms"]/1000))' \
    "$ARCHIVE/heartbeat.json" 2>/dev/null || echo "?"
}

heartbeat_ok_count() {
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("ok", 0))' "$ARCHIVE/heartbeat.json" 2>/dev/null || echo "?"
}

volume_exists() { "${DOCKER[@]}" volume inspect "$1" >/dev/null 2>&1; }

# Can the configured user log in to the configured database with POSTGRES_PASSWORD, the way the
# other containers do? The image trusts the socket and 127.0.0.1, so connect to the container's
# own network address, where pg_hba asks for the password (bridge networking, i.e. macOS).
db_login_ok() {
  # shellcheck disable=SC2016  # expanded inside the container
  PGPASSWORD=$POSTGRES_PASSWORD "${COMPOSE[@]}" exec -T -e PGPASSWORD timescale sh -c \
    'psql -h "$(hostname -i | cut -d" " -f1)" -U "$1" -d "$2" -tAc "SELECT 1"' sh \
    "$POSTGRES_USER" "${GRT_DB:-$POSTGRES_DB}" >/dev/null 2>&1
}

now_ms() { python3 -c 'import time; print(int(time.time()*1000))'; }
