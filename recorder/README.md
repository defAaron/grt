# Raw recorder (Stage 0)

This recorder fetches the 5 GRT GTFS-rt feeds every 15 s and both static zips every 6 h. It writes the raw bytes to an immutable archive and doesn't parse anything. It uses only the standard library, so there are no dependencies to break.

**Where it runs:** once the Stage 5a host is live, its recorder is the primary archive. Until then, **grokbot** (`/workspace/grt-archive`) and the macOS LaunchAgent described below are best-effort backups. Both can sleep, and grokbot's archive has gaps (for example 7:59 PM–12:48 AM Toronto time on 5–6 Dec). Copy grokbot's archive to the Mac or host before the Stage 2 backfill.

## Archive layout

The default root is `~/grt-archive`, set with `--archive` or `GRT_ARCHIVE_DIR`. It's kept outside the repo so `git clean` can't touch it.

```
rt/<feed>/<YYYY-MM-DD UTC>/<fetch_unix_ms>.pb.gz     gzipped raw protobuf (feeds: bus_vp bus_tu ion_vp ion_tu alerts)
static/<feed>/<YYYY-MM-DD UTC>/<fetch_unix_ms>.zip   raw static zip (bus_static ion_static)
manifest/<YYYY-MM-DD UTC>.jsonl                      every fetch attempt: status, bytes, sha256, latency, path, error
heartbeat.json                                       last cycle time and ok/total count
```

- **Immutable:** each file is written to a temp file and then hard-linked into place. If a file with that name already exists, the write fails rather than overwriting it.
- **Deduplicated:** if a feed returns exactly the same bytes as its last stored payload, the fetch is logged in the manifest as `"duplicate": true` and not stored again. The feed changes about every 30 s, so roughly every other poll is a duplicate.
- **Timestamps:** `fetch_unix_ms` is the local fetch time. The feed's own `header.timestamp` is read later, when the payload is parsed.
- **Size:** each 30 s cycle is about 92 KB gzipped (gzip shrinks it about 3.5x). That's an estimate of roughly 265 MB/day at mid-afternoon volume. Measure the real number with `du -sh ~/grt-archive/rt/*`.

## Run it

```bash
python3 -m recorder.recorder --once                      # one cycle, for a quick check
python3 -m recorder.recorder --archive ~/grt-archive     # foreground
ops/install-recorder.sh                                  # macOS LaunchAgent; stops while the Mac sleeps (see below)
```

## Running on macOS (LaunchAgent)

`ops/install-recorder.sh` copies the recorder to `~/.local/share/grt-recorder`, because launchd jobs can't read `~/Desktop` without a privacy grant. It then installs the LaunchAgent `local.grt.recorder` with `KeepAlive`, which restarts the recorder if it crashes and starts it at login. The recorder runs under `caffeinate -i -s`.

Re-run the install script after you change `recorder.py`. Remove the agent with `ops/install-recorder.sh uninstall`; the archive is kept.

```bash
launchctl print gui/$(id -u)/local.grt.recorder | grep -E 'state|pid'   # is it running?
tail -f ~/Library/Logs/grt-recorder.log                                 # live log
cat ~/grt-archive/heartbeat.json                                        # last cycle
```

**Limits on a laptop:** `caffeinate -s` blocks sleep only while the Mac is on AC power. **Closing the lid on battery still sleeps the Mac and stops recording**, and every gap is training data you can't get back. Keep it plugged in with the lid open, or move the recorder to an always-on box or VPS. Gaps show up in the manifest as missing time ranges.

**Optional paging:** set `GRT_HEALTHCHECK_URL` (for example, a Healthchecks.io ping URL) before running the install script. The recorder pings it after every cycle in which all fetches succeeded, so if the pings stop you get an alert.
