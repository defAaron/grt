#!/usr/bin/env bash
# Install (or update) the raw recorder as a macOS LaunchAgent that restarts on crash/login.
# Code is copied out of the repo because launchd jobs can't read ~/Desktop without a TCC grant.
# Usage: ops/install-recorder.sh            install/update and (re)start
#        ops/install-recorder.sh uninstall  stop and remove the agent (archive is kept)
set -euo pipefail

LABEL=local.grt.recorder
REPO="$(cd "$(dirname "$0")/.." && pwd)"
INSTALL_DIR="$HOME/.local/share/grt-recorder"
ARCHIVE="${GRT_ARCHIVE_DIR:-$HOME/grt-archive}"
LOG="$HOME/Library/Logs/grt-recorder.log"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PYTHON="${PYTHON:-$(command -v python3)}"
DOMAIN="gui/$(id -u)"

if [[ "${1:-}" == "uninstall" ]]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "removed $LABEL (archive left at $ARCHIVE)"
  exit 0
fi

mkdir -p "$INSTALL_DIR/recorder" "$ARCHIVE" "$(dirname "$PLIST")" "$(dirname "$LOG")"
cp "$REPO/recorder/__init__.py" "$REPO/recorder/recorder.py" "$INSTALL_DIR/recorder/"

sed -e "s|__PYTHON__|$PYTHON|" -e "s|__ARCHIVE__|$ARCHIVE|" -e "s|__INSTALL_DIR__|$INSTALL_DIR|" \
    -e "s|__LOG__|$LOG|g" -e "s|__HEALTHCHECK_URL__|${GRT_HEALTHCHECK_URL:-}|" \
    "$REPO/ops/launchd/$LABEL.plist.template" > "$PLIST"
plutil -lint "$PLIST" >/dev/null

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "started $LABEL -> archive $ARCHIVE, log $LOG"
