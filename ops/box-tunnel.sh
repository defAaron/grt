#!/usr/bin/env bash
# Runs cloudflared and restarts it with backoff (started by ops/box-up.sh, detached).
#   GRT_TUNNEL=quick  No account. A random https://<words>.trycloudflare.com URL, new on every
#                     start, written to GRT_TUNNEL_URL_FILE once the tunnel is connected.
#   GRT_TUNNEL=named  Stable hostname. Runs GRT_TUNNEL_NAME from ~/.cloudflared/config.yml, or uses
#                     TUNNEL_TOKEN from the environment / .env. Credentials never go in the repo.
# Every attempt ends in a one-line verdict in $RUN_DIR/tunnel-status.txt: "CONNECTED ..." or
# "UNREACHABLE ...", with a diagnosis when the network blocks Cloudflare's tunnel edge.
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

mode=${GRT_TUNNEL:-quick}
connect_secs=${GRT_TUNNEL_CONNECT_SECS:-60}
backoff=15
max_backoff=900
attempt=0
cf=""
trap '[[ -n $cf ]] && kill "$cf" 2>/dev/null; exit 0' TERM INT HUP

status() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >"$STATUS_FILE.tmp" && mv "$STATUS_FILE.tmp" "$STATUS_FILE"; log "$*"; }

diagnose() {  # $1 = log text of this attempt
  if echo "$1" | grep -qE 'TLS handshake with edge|failed to dial to edge|no recent network activity|hard_fail=true|edge discovery'; then
    echo "Cloudflare's tunnel edge is unreachable from this network (outbound port 7844 TCP/UDP looks blocked). Campus Wi-Fi such as eduroam and some VMs block tunnels: try another network, e.g. a phone hotspot."
  elif echo "$1" | grep -qiE '429|too many requests|rate limit'; then
    echo "trycloudflare.com refused a new quick tunnel (rate limited); waiting before retrying."
  elif echo "$1" | grep -qiE 'no such host|server misbehaving|lookup .* failed'; then
    echo "DNS lookups for Cloudflare fail: is the network up?"
  else
    echo "cloudflared did not connect within ${connect_secs} s; see $RUN_DIR/tunnel.log."
  fi
}

while true; do
  attempt=$((attempt + 1))
  if [[ $mode == named ]]; then
    if [[ -n ${TUNNEL_TOKEN:-} ]]; then
      args=(tunnel --no-autoupdate run)
    else
      args=(tunnel --no-autoupdate run "${GRT_TUNNEL_NAME:?set GRT_TUNNEL_NAME or TUNNEL_TOKEN}")
    fi
  else
    args=(tunnel --no-autoupdate --url "http://127.0.0.1:$HTTP_PORT")
  fi
  start=$(($(wc -l <"$RUN_DIR/tunnel.log" 2>/dev/null || echo 0) + 1))
  log "attempt $attempt: cloudflared ${args[*]}"
  "$CLOUDFLARED" "${args[@]}" >>"$RUN_DIR/tunnel.log" 2>&1 &
  cf=$!

  connected=0
  for _ in $(seq "$connect_secs"); do
    sleep 1
    if tail -n +"$start" "$RUN_DIR/tunnel.log" | grep -q 'Registered tunnel connection'; then connected=1; break; fi
    kill -0 "$cf" 2>/dev/null || break
  done
  text=$(tail -n +"$start" "$RUN_DIR/tunnel.log")

  if ((connected)); then
    if [[ $mode == quick ]]; then
      url=$(echo "$text" | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1)
      echo "$url" >"$URL_FILE.tmp" && mv "$URL_FILE.tmp" "$URL_FILE"
      status "CONNECTED $url (quick tunnel: the URL changes on every restart)"
    else
      status "CONNECTED named tunnel ${GRT_TUNNEL_NAME:-(token)}"
    fi
    backoff=15
    wait "$cf"
    status "DISCONNECTED: cloudflared exited ($?); restarting in ${backoff} s"
  else
    kill "$cf" 2>/dev/null
    wait "$cf" 2>/dev/null
    rm -f -- "${URL_FILE:?}"   # never leave a dead quick-tunnel URL behind
    status "UNREACHABLE (attempt $attempt, retry in ${backoff} s): $(diagnose "$text")"
  fi
  cf=""
  sleep "$backoff" &
  wait $!
  backoff=$((backoff * 2))
  ((backoff > max_backoff)) && backoff=$max_backoff
done
