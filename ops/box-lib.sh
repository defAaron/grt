# Shared helpers for ops/box-*.sh, ops/backup*.sh and ops/smoke.sh (sourced, not run).
# Host: this Linux box, no systemd, Docker started by hand, Cloudflare Tunnel in front.
# shellcheck shell=bash disable=SC2034  # variables are used by the scripts that source this file

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$REPO" || exit 1
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

RUN_DIR=${GRT_RUN_DIR:-/workspace/grt-run}            # pid files and logs, outside the repo
ARCHIVE=${GRT_ARCHIVE_DIR:-/workspace/grt-archive}
HTTP_PORT=${GRT_HTTP_PORT:-8080}
DOCKER_ROOT=${GRT_DOCKER_ROOT:-/workspace/grt-docker} # images and volumes (the DB) live on /workspace
URL_FILE=${GRT_TUNNEL_URL_FILE:-/workspace/code/grt-tunnel-url.txt}
CLOUDFLARED=${GRT_CLOUDFLARED:-$(command -v cloudflared || echo "$HOME/.local/bin/cloudflared")}
mkdir -p "$RUN_DIR"

log() { printf '%s %s\n' "$(date '+%F %T')" "$*"; }

# docker without sudo if this user may use the socket, otherwise passwordless sudo.
if docker info >/dev/null 2>&1; then DOCKER=(docker); else DOCKER=(sudo -n docker); fi
COMPOSE=("${DOCKER[@]}" compose -f "$REPO/docker-compose.prod.yml")

dockerd_up() { "${DOCKER[@]}" info >/dev/null 2>&1; }

pid_alive() { [[ -f $1 ]] && kill -0 "$(cat "$1")" 2>/dev/null; }

# Host pids of recorder processes that are NOT the stack's recorder container: the old
# /workspace/grt-recorder loop (run.sh and its python child) or any other recorder.recorder.
# Patterns are anchored on the executable, so shells that merely mention them don't match.
foreign_recorders() {
  local ours="" cid pid
  cid=$("${COMPOSE[@]}" ps -q recorder 2>/dev/null || true)
  if [[ -n $cid ]]; then
    ours=$("${DOCKER[@]}" top "$cid" -eo pid 2>/dev/null | tail -n +2 | tr -s ' \n' ' ')
  fi
  for pid in $(pgrep -f '^[^ ]*python[0-9.]* +(-[^ ]+ +)*-m +recorder\.recorder( |$)'
               pgrep -f '^[^ ]*bash +[^ ]*grt-recorder/run\.sh'); do
    [[ " $ours " == *" $pid "* ]] || echo "$pid"
  done
}

heartbeat_age() {
  python3 -c 'import json,sys,time; print(int(time.time()-json.load(open(sys.argv[1]))["unix_ms"]/1000))' \
    "$ARCHIVE/heartbeat.json" 2>/dev/null || echo "?"
}
