#!/usr/bin/env bash
# Runs cloudflared and restarts it if it exits (started by ops/box-up.sh with setsid).
#   GRT_TUNNEL=quick  No account. A random https://<words>.trycloudflare.com URL, new on every
#                     start, written to GRT_TUNNEL_URL_FILE (default /workspace/code/grt-tunnel-url.txt).
#   GRT_TUNNEL=named  Stable hostname. Runs GRT_TUNNEL_NAME from ~/.cloudflared/config.yml, or uses
#                     TUNNEL_TOKEN from the environment / .env. Credentials never go in the repo.
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

[[ -x $CLOUDFLARED ]] || { log "cloudflared not found at $CLOUDFLARED (docs/deploy.md §1)"; exit 1; }
mode=${GRT_TUNNEL:-quick}
while true; do
  if [[ $mode == named ]]; then
    if [[ -n ${TUNNEL_TOKEN:-} ]]; then
      args=(tunnel --no-autoupdate run)
    else
      args=(tunnel --no-autoupdate run "${GRT_TUNNEL_NAME:?set GRT_TUNNEL_NAME or TUNNEL_TOKEN}")
    fi
  else
    args=(tunnel --no-autoupdate --url "http://127.0.0.1:$HTTP_PORT")
  fi
  log "starting: cloudflared ${args[*]}"
  start=$(($(wc -l <"$RUN_DIR/tunnel.log" 2>/dev/null || echo 0) + 1))
  "$CLOUDFLARED" "${args[@]}" >>"$RUN_DIR/tunnel.log" 2>&1 &
  cf=$!
  if [[ $mode == quick ]]; then
    for _ in $(seq 60); do
      url=$(tail -n +"$start" "$RUN_DIR/tunnel.log" | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1)
      if [[ -n $url ]]; then
        echo "$url" >"$URL_FILE.tmp" && mv "$URL_FILE.tmp" "$URL_FILE"
        log "quick tunnel URL: $url"
        break
      fi
      sleep 1
    done
  fi
  wait "$cf"
  log "cloudflared exited ($?); restarting in 10 s"
  sleep 10
done
