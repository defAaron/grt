#!/usr/bin/env bash
# Build the web app (UW "Is my bus late?" page at /, map at /map) into GRT_WEB_DIST, outside the
# repo, from a git ref, without touching this checkout:
#   ops/build-web.sh                     # default ref: origin/feat/uw-page (PR #28, unmerged)
#   ops/build-web.sh origin/main         # once #28 is merged
# Uses a temporary detached worktree; needs node 22 + npm (macOS: brew install node@22).
set -euo pipefail
# shellcheck source=ops/box-lib.sh
source "$(dirname "$0")/box-lib.sh"

ref=${1:-origin/feat/uw-page}
src="$RUN_DIR/web-src"
command -v npm >/dev/null || { log "npm not found (macOS: brew install node@22)"; exit 1; }

case $ref in  # fetch the branch by name, so single-branch clones work too
  origin/*) git -C "$REPO" fetch --quiet origin "+refs/heads/${ref#origin/}:refs/remotes/$ref" ;;
  *) git -C "$REPO" fetch --quiet origin ;;
esac
git -C "$REPO" worktree remove --force "$src" 2>/dev/null || true
git -C "$REPO" worktree add --quiet --detach "$src" "$ref"
log "building $ref ($(git -C "$src" rev-parse --short HEAD)) with node $(node --version)"
(cd "$src/web" && npm ci --no-audit --no-fund && npm run build)
grep -q "Unofficial student project" "$src"/web/dist/assets/*.js || { log "build has no disclaimer text; refusing"; exit 1; }

mkdir -p "$(dirname "$WEB_DIST")"
rm -rf -- "${WEB_DIST:?}.new"
cp -R "$src/web/dist" "$WEB_DIST.new"
rm -rf -- "${WEB_DIST:?}.old"
if [[ -d $WEB_DIST ]]; then mv "$WEB_DIST" "$WEB_DIST.old"; fi
mv "$WEB_DIST.new" "$WEB_DIST"
rm -rf -- "${WEB_DIST:?}.old"
git -C "$REPO" worktree remove --force "$src"
log "web build ready: $WEB_DIST (served at / by the proxy; restart not needed)"
