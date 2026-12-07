#!/usr/bin/env bash
# Create .env (gitignored, mode 600) from .env.example for this host, once:
#   ops/init-env.sh
# Generates POSTGRES_PASSWORD, sets GRT_POLLER_SINCE_MS to now (the live poller streams only
# newer archive files; older ones go through processor.backfill) and fills the host's paths.
# Never overwrites an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -e .env ]]; then
  echo ".env already exists; leaving it alone (edit it by hand)." >&2
  exit 0
fi
umask 077
if [[ $(uname -s) == Darwin ]]; then
  archive="$HOME/grt-archive" web="$HOME/grt-deploy-state/web-dist" recorder=0
else
  archive=/workspace/grt-archive web=/workspace/code/grt-web-dist recorder=1
fi
python3 - "$archive" "$web" "$recorder" <<'PY'
import secrets, sys, time
archive, web, recorder = sys.argv[1:]
values = {
    "POSTGRES_PASSWORD": secrets.token_hex(24),
    "GRT_POLLER_SINCE_MS": str(int(time.time() * 1000)),
    "GRT_ARCHIVE_DIR": archive,
    "GRT_WEB_DIST": web,
    "GRT_RUN_RECORDER": recorder,
}
out = []
for line in open(".env.example"):
    key = line.split("=", 1)[0]
    if "=" in line and not line.startswith("#") and key in values:
        line = f"{key}={values.pop(key)}\n"
    out.append(line)
out += [f"{k}={v}\n" for k, v in values.items()]
with open(".env", "w") as f:
    f.writelines(out)
PY
chmod 600 .env
echo "wrote .env (password generated; GRT_ARCHIVE_DIR=$archive, GRT_WEB_DIST=$web, GRT_RUN_RECORDER=$recorder)"
echo "optional: add GRT_ALERT_WEBHOOK=<Discord/Slack webhook URL> to .env"
