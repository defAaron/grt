#!/usr/bin/env bash
# Post-deploy verification (docs/deploy.md). Run on the VPS from the repo checkout:
#   ops/smoke.sh               # status checks
#   ops/smoke.sh --test-alert  # also send a test page to GRT_ALERT_WEBHOOK
# Exits non-zero if any check fails.
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
: "${GRT_DOMAIN:?Set GRT_DOMAIN in .env}"
compose=(docker compose -f docker-compose.prod.yml)
fail=0

echo "== containers"
"${compose[@]}" ps --format 'table {{.Service}}\t{{.Status}}'

echo "== heartbeat, static schedule end dates${1:+, test alert}"
# watchdog has the archive (read-only), the database and GRT_ALERT_WEBHOOK.
"${compose[@]}" exec -T watchdog /app/.venv/bin/python -m quality.status --archive /archive "$@" || fail=1

echo "== https://$GRT_DOMAIN/api/health"
curl -fsS --max-time 15 "https://$GRT_DOMAIN/api/health" || fail=1
echo

echo "== https://$GRT_DOMAIN/ (web page)"
curl -fsS --max-time 15 -o /dev/null -w '%{http_code} %{ssl_verify_result}\n' "https://$GRT_DOMAIN/" || fail=1

if ((fail)); then
  echo "SMOKE CHECK FAILED" >&2
else
  echo "smoke check passed"
fi
exit "$fail"
