#!/usr/bin/env bash
# Post-start checks (docs/deploy.md). Run on the stack's host (macOS or Linux) from the checkout:
#   ops/smoke.sh                                   # base URL: the quick-tunnel URL file
#   ops/smoke.sh https://<words>.trycloudflare.com # or any base URL (named tunnel, or
#                                                  # http://127.0.0.1:8080 for local only)
#   ops/smoke.sh <base-url> --test-alert           # also send a test page to GRT_ALERT_WEBHOOK
# Exits non-zero if any check fails.
set -uo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

base=${1:-$(cat "$URL_FILE" 2>/dev/null || true)}
[[ -n $base ]] || { echo "usage: ops/smoke.sh <base-url> [--test-alert]" >&2; exit 2; }
base=${base%/}
test_alert=""
[[ ${2:-} == --test-alert ]] && test_alert=--test-alert
fail=0

echo "== containers"
"${COMPOSE[@]}" ps --format 'table {{.Service}}\t{{.Status}}' || fail=1

echo "== heartbeat and static schedule end dates${test_alert:+, test alert}"
# The watchdog container has the archive (read-only), the database and GRT_ALERT_WEBHOOK.
# shellcheck disable=SC2086  # $test_alert is empty or one word (bash 3.2 has no safe empty arrays)
"${COMPOSE[@]}" exec -T watchdog /app/.venv/bin/python -m quality.status --archive /archive $test_alert || fail=1

echo "== $base/api/health"
health=$(curl -fsS --max-time 20 "$base/api/health") || fail=1
echo "$health"
if ! python3 -c 'import json,sys; sys.exit(not json.loads(sys.argv[1])["database"])' "$health" 2>/dev/null; then
  echo "FAIL: /api/health does not report database: true" >&2
  fail=1
fi

echo "== $base/ (UW page)"
code=$(curl -sS --max-time 20 -o "$RUN_DIR/smoke-index.html" -w '%{http_code}' "$base/") || fail=1
echo "HTTP $code"
[[ $code == 200 ]] || fail=1
# The disclaimer is rendered by the JS bundle, so check the bundle the page loads.
js=$(grep -oE '/assets/index-[A-Za-z0-9_-]+\.js' "$RUN_DIR/smoke-index.html" | head -1)
if [[ -n $js ]] && curl -fsS --max-time 20 "$base$js" | grep -q "Unofficial student project"; then
  echo "disclaimer text found in $js"
else
  echo "FAIL: disclaimer text not found in the page bundle" >&2
  fail=1
fi

if ((fail)); then
  echo "SMOKE CHECK FAILED" >&2
else
  echo "smoke check passed"
fi
exit "$fail"
