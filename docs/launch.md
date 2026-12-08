# Launch kit (Mon 7 Dec 2026)

A short checklist for launch day (Stage 5d) plus two draft posts. The commands and paths come from [deploy.md](deploy.md) (PR #27) and the UW page (PR #28). Both have to merge before this doc matches `main`.

Never put metrics, accuracy figures or user numbers in a post. Production figures come only from Grafana or the model card, and the model card doesn't exist yet: model work starts Fri 18 Dec.

## 1. Merge the open PRs

Aaron reviews and merges. Checked on 7 Dec against `main` at `d316b97`:

- **#27 (`feat/deploy`) and #28 (`feat/uw-page`) merge cleanly in either order.** They touch no files in common, and both orders give the same tree. On the combined tree, `pytest` passed (DB and Redis tests skipped offline), `ruff` reported nothing, and the web build and `vitest` passed.
- **#26 (`docs/prioritize-gradient-boosted-model`) conflicts with #27 in `docs/stages.md`.** The conflicts are in the Stage 5a/5b/5c rows of the stage table and the Stage 5a–5c sections. The fix is to keep #27's Stage 5a text (Mac host, Linux backup) and #26's Stage 5b/5c text (GBT from 18 Dec).

Suggested order:

1. #27 (deploy), then #28 (UW page), or the other way round.
2. #26, after rebasing it on the new `main` to resolve `docs/stages.md`.
3. This PR (docs only, merges cleanly after any of the above).

Merging doesn't require restarting the Mac stack. It runs from the `~/grt-deploy` checkout and the web build in `~/grt-deploy-state/web-dist`. Once #28 is on `main`, the next web rebuild can be `ops/build-web.sh origin/main` ([deploy.md](deploy.md) §1).

## 2. Start the Mac stack

On the Mac, plugged in and with the lid open (a closed lid pauses everything):

```sh
cd ~/grt-deploy
ops/box-up.sh        # safe to re-run; starts Docker, the stack, the quick tunnel, backups
ops/box-status.sh    # tunnel CONNECTED, heartbeat age, archive writer
ops/smoke.sh         # defaults to the quick-tunnel URL; exit 0 = all checks passed
```

- [ ] `box-up.sh` finished without `REFUSING TO START`
- [ ] `box-status.sh` shows the tunnel `CONNECTED` and a fresh heartbeat
- [ ] `smoke.sh` exits 0

## 3. Get the current URL

```sh
cat ~/grt-deploy-state/tunnel-url.txt
```

This is a `https://<words>.trycloudflare.com` quick-tunnel URL. It **changes every time the tunnel restarts** (`box-down.sh && box-up.sh`, a reboot, or cloudflared dying). Read it again right before posting, and again after any restart. Posts that are already out keep the old link, so avoid restarts on launch day.

## 4. Phone test

Use your phone on mobile data (not the Mac's Wi-Fi), so the test goes through the tunnel the way a stranger's would.

- [ ] **ION 301 at UW Station:** open the URL. The page loads on the default preset (ION 301 southbound, stop 6004) with arrivals, or "No predicted arrivals in the latest update." if nothing is running (late at night). Try ION 301 northbound (6120).
- [ ] **A bus preset:** tap "UW Station #1223" (or "Davis Centre #1123"). Each arrival shows a label like "on time", "3 min late" or "2 min early".
- [ ] **Stale banner:** with a stop loaded, turn on airplane mode and wait about 15 s (one refresh cycle). A warning banner appears: "Couldn't refresh. Showing data from …", and the old times stay on screen. Turn airplane mode off, and the banner clears on the next refresh.
- [ ] **Footer:** the unofficial-project disclaimer and the Region of Waterloo / ECCC attribution are at the bottom. There are no GRT or Region logos.
- [ ] **`/map`** opens (optional; it's heavier on a phone).

If anything fails, don't post. Check `ops/box-status.sh` and the logs listed in [deploy.md](deploy.md) §3.

## 5. Post

Paste the current URL from step 3 over `<URL>`. X counts any link as 23 characters, so both drafts stay under 280 with the URL in place. Each draft carries the disclaimer, so keep it if you edit.

**Draft 1 (for UW students)**

```text
Is your bus late? I built a small page for UW: live delays for ION 301 at UW Station and the campus bus stops, computed from GRT's open data feeds. Try it on your phone: <URL>

Unofficial student project, not affiliated with GRT or the Region of Waterloo.
```

**Draft 2 (the build)**

```text
Side project: a pipeline that records GRT's live GTFS-realtime feed every ~30 s and joins it to the schedule to compute real delays (the feed has no delay field). UW page: <URL>

Unofficial; not affiliated with GRT or the Region of Waterloo.
```

After posting:

- [ ] Keep the Mac awake and plugged in. The site is only up while the Mac is awake.
- [ ] If the tunnel restarts, the posted link dies. Reply to the post with the new URL from `~/grt-deploy-state/tunnel-url.txt`.
- [ ] A stable hostname needs a named tunnel ([deploy.md](deploy.md) §5). That can wait until after launch.
