"""Raw GRT GTFS-rt / GTFS static recorder (Stage 0).

Stdlib only, no parsing: bytes go to disk before anything can fail on them.

Layout under the archive root (default ./archive, override with GRT_ARCHIVE_DIR):

    rt/<feed>/<YYYY-MM-DD UTC>/<fetch_unix_ms>.pb.gz    gzipped raw protobuf
    static/<feed>/<YYYY-MM-DD UTC>/<fetch_unix_ms>.zip  raw static zip
    manifest/<YYYY-MM-DD UTC>.jsonl                     one line per fetch attempt
    heartbeat.json                                      last successful cycle

Files are never overwritten (written to a temp file, then hard-linked into place,
which fails if the name exists). A fetch whose bytes are identical to the previous
stored payload for that feed is logged in the manifest as a duplicate but not stored
again.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import logging
import os
import signal
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

BASE = "https://webapps.regionofwaterloo.ca/api/grt-routes/api"

RT_FEEDS = {
    "bus_vp": f"{BASE}/vehiclepositions/1",
    "bus_tu": f"{BASE}/tripupdates/1",
    "ion_vp": f"{BASE}/vehiclepositions/2",
    "ion_tu": f"{BASE}/tripupdates/2",
    "alerts": f"{BASE}/alerts",
}

STATIC_FEEDS = {
    "bus_static": f"{BASE}/staticfeeds/1",
    "ion_static": f"{BASE}/staticfeeds/2",
}

USER_AGENT = "grt-delay-recorder/0.1 (student project)"
log = logging.getLogger("recorder")


@dataclass
class FetchResult:
    feed: str
    kind: str  # "rt" | "static"
    fetch_unix_ms: int
    status: int | None
    body: bytes | None
    elapsed_ms: int
    error: str | None = None


def utc_date(unix_ms: int) -> str:
    return dt.datetime.fromtimestamp(unix_ms / 1000, tz=dt.timezone.utc).strftime("%Y-%m-%d")


def fetch(feed: str, url: str, kind: str, timeout: float) -> FetchResult:
    start = time.monotonic()
    fetch_ms = int(time.time() * 1000)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            status = resp.status
        err = None
    except urllib.error.HTTPError as e:
        body, status, err = None, e.code, f"HTTPError: {e}"
    except Exception as e:  # network errors, timeouts, TLS
        body, status, err = None, None, f"{type(e).__name__}: {e}"
    elapsed = int((time.monotonic() - start) * 1000)
    return FetchResult(feed, kind, fetch_ms, status, body, elapsed, err)


def write_immutable(path: Path, data: bytes) -> None:
    """Write data to path atomically; raise FileExistsError if path already exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(tmp, path)  # fails with FileExistsError instead of overwriting
    finally:
        tmp.unlink(missing_ok=True)


def archive_path(root: Path, r: FetchResult) -> Path:
    ext = ".pb.gz" if r.kind == "rt" else ".zip"
    return root / r.kind / r.feed / utc_date(r.fetch_unix_ms) / f"{r.fetch_unix_ms}{ext}"


class Recorder:
    def __init__(self, root: Path, timeout: float = 10.0, healthcheck_url: str | None = None):
        self.root = root
        self.timeout = timeout
        self.healthcheck_url = healthcheck_url
        self.last_hash: dict[str, str] = {}
        self._manifest_lock = threading.Lock()

    def store(self, r: FetchResult) -> dict:
        rec = {
            "feed": r.feed,
            "kind": r.kind,
            "fetch_unix_ms": r.fetch_unix_ms,
            "status": r.status,
            "elapsed_ms": r.elapsed_ms,
            "bytes": len(r.body) if r.body is not None else None,
            "sha256": None,
            "path": None,
            "duplicate": False,
            "error": r.error,
        }
        if r.body is not None and r.status == 200:
            digest = hashlib.sha256(r.body).hexdigest()
            rec["sha256"] = digest
            if self.last_hash.get(r.feed) == digest:
                rec["duplicate"] = True
            else:
                path = archive_path(self.root, r)
                data = gzip.compress(r.body, compresslevel=6) if r.kind == "rt" else r.body
                try:
                    write_immutable(path, data)
                    rec["path"] = str(path.relative_to(self.root))
                    self.last_hash[r.feed] = digest
                except FileExistsError:
                    rec["error"] = "FileExistsError: refused to overwrite"
                except OSError as e:
                    rec["error"] = f"{type(e).__name__}: {e}"
        self.append_manifest(rec)
        return rec

    def append_manifest(self, rec: dict) -> None:
        path = self.root / "manifest" / f"{utc_date(rec['fetch_unix_ms'])}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._manifest_lock, open(path, "a") as f:
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")

    def run_batch(self, feeds: dict[str, str], kind: str) -> list[dict]:
        with ThreadPoolExecutor(max_workers=len(feeds)) as pool:
            results = list(pool.map(lambda kv: fetch(kv[0], kv[1], kind, self.timeout), feeds.items()))
        return [self.store(r) for r in results]

    def heartbeat(self, recs: list[dict]) -> None:
        ok = sum(1 for r in recs if r["status"] == 200 and not r["error"])
        hb = {"unix_ms": int(time.time() * 1000), "ok": ok, "total": len(recs)}
        tmp = self.root / ".heartbeat.tmp"
        tmp.write_text(json.dumps(hb))
        os.replace(tmp, self.root / "heartbeat.json")  # heartbeat is mutable by design
        if self.healthcheck_url and ok == len(recs):
            try:
                urllib.request.urlopen(self.healthcheck_url, timeout=5).close()
            except Exception as e:
                log.warning("healthcheck ping failed: %s", e)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Record raw GRT GTFS-rt and static feeds.")
    p.add_argument("--archive", default=os.environ.get("GRT_ARCHIVE_DIR", "archive"))
    p.add_argument("--interval", type=float, default=15.0, help="seconds between RT polls")
    p.add_argument("--static-interval", type=float, default=6 * 3600, help="seconds between static fetches")
    p.add_argument("--timeout", type=float, default=10.0)
    p.add_argument("--once", action="store_true", help="one RT + static cycle, then exit")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    root = Path(args.archive).resolve()
    root.mkdir(parents=True, exist_ok=True)
    rec = Recorder(root, args.timeout, os.environ.get("GRT_HEALTHCHECK_URL"))
    log.info("recording to %s every %.0fs", root, args.interval)

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    next_static = 0.0
    while not stop.is_set():
        cycle_start = time.monotonic()
        recs = rec.run_batch(RT_FEEDS, "rt")
        if cycle_start >= next_static:
            recs += rec.run_batch(STATIC_FEEDS, "static")
            next_static = cycle_start + args.static_interval
        rec.heartbeat(recs)
        summary = " ".join(
            f"{r['feed']}={'ERR' if r['error'] else ('dup' if r['duplicate'] else r['bytes'])}" for r in recs
        )
        log.info(summary)
        if args.once:
            break
        stop.wait(max(0.0, args.interval - (time.monotonic() - cycle_start)))
    log.info("stopped")


if __name__ == "__main__":
    main()
