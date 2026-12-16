#!/usr/bin/env bash
# Create .env (gitignored, mode 600) from .env.example for this host:
#   ops/init-env.sh
# Generates POSTGRES_PASSWORD and GRT_GRAFANA_ADMIN_PASSWORD, sets GRT_POLLER_SINCE_MS to now
# (the live poller streams only newer archive files; older ones go through processor.backfill)
# and fills the host's paths.
# Safe to re-run: an existing .env is kept as it is. Its password must stay, because the
# database volume was created with it. Only the keys this script sets and the file lacks
# entirely are appended; other keys are optional (see .env.example).
set -euo pipefail
cd "$(dirname "$0")/.."

umask 077
if [[ $(uname -s) == Darwin ]]; then
  archive="$HOME/grt-archive" web="$HOME/grt-deploy-state/web-dist" recorder=0 project=""
else
  archive=/workspace/grt-archive web=/workspace/code/grt-web-dist recorder=1 project=grt
fi
python3 - "$archive" "$web" "$recorder" "$project" <<'PY'
import os, secrets, sys, time
archive, web, recorder, project = sys.argv[1:]
values = {
    "POSTGRES_PASSWORD": secrets.token_hex(24),
    # Grafana admin (monitoring, localhost only); used when the grafana-data volume is created.
    "GRT_GRAFANA_ADMIN_PASSWORD": secrets.token_hex(16),
    "GRT_POLLER_SINCE_MS": str(int(time.time() * 1000)),
    "GRT_ARCHIVE_DIR": archive,
    "GRT_WEB_DIST": web,
    "GRT_RUN_RECORDER": recorder,
    # Linux: keep project `grt` (the box's prod volumes); macOS: empty = grt-prod.
    "GRT_COMPOSE_PROJECT": project,
}
def keys(path):
    with open(path) as f:
        return {l.split("=", 1)[0].strip(): l.split("=", 1)[1].strip()
                for l in f if "=" in l and not l.lstrip().startswith("#")}

if os.path.exists(".env"):
    have = keys(".env")
    add = {k: v for k, v in values.items() if v and k not in have}
    if add:
        with open(".env", "a") as f:
            f.write("\n# Added by ops/init-env.sh (missing keys only; existing lines unchanged)\n")
            f.writelines(f"{k}={v}\n" for k, v in add.items())
    print("kept the existing .env (its POSTGRES_PASSWORD is the one the database volume was created with)")
    print("appended missing keys: " + (", ".join(k + ("=<generated>" if k.endswith("PASSWORD") else "") for k in add) or "none"))
    required = ("POSTGRES_PASSWORD", "GRT_POLLER_SINCE_MS", "GRT_ARCHIVE_DIR", "GRT_WEB_DIST", "GRT_GRAFANA_ADMIN_PASSWORD")
    empty = [k for k in required if not {**have, **add}.get(k)]
    if empty:
        print("WARNING: empty in .env, set them by hand: " + ", ".join(empty))
    sys.exit(0)

out = []
for line in open(".env.example"):
    key = line.split("=", 1)[0]
    if "=" in line and not line.startswith("#") and key in values:
        line = f"{key}={values.pop(key)}\n"
    out.append(line)
out += [f"{k}={v}\n" for k, v in values.items()]
with open(".env", "w") as f:
    f.writelines(out)
print(f"wrote .env (password generated; GRT_ARCHIVE_DIR={archive}, GRT_WEB_DIST={web}, GRT_RUN_RECORDER={recorder})")
print("optional: add GRT_ALERT_WEBHOOK=<Discord/Slack webhook URL> to .env")
PY
chmod 600 .env
