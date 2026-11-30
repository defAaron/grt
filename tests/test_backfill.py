"""Backfill manifest merges archives read-only, primary first."""

from pathlib import Path

from processor.backfill import build_manifest, gaps


def snapshot(root: Path, feed: str, fetch_ms: int, body: bytes) -> Path:
    path = root / "rt" / feed / "2026-11-26" / f"{fetch_ms}.pb.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


def tree(root: Path):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


def test_manifest_dedupes_by_feed_and_fetch_time(tmp_path):
    mac, grok = tmp_path / "mac", tmp_path / "grok"
    primary = snapshot(mac, "bus_tu", 1795700000000, b"mac")
    snapshot(grok, "bus_tu", 1795700000000, b"grok")  # same feed + fetch time: primary wins
    snapshot(grok, "ion_tu", 1795700000000, b"other feed")  # same time, different feed: kept
    snapshot(grok, "bus_tu", 1795700300000, b"fills a gap")
    snapshot(mac, "bus_tu", 1795700330000, b"mac")
    snapshot(mac, "bus_tu", 1795799999999, b"after cutoff")
    before = tree(tmp_path)

    rows, duplicates = build_manifest([mac, grok], until_ms=1795700400000)

    assert [(feed, ms, src) for _, ms, feed, src, _ in rows] == [
        ("bus_tu", 1795700000000, 0),
        ("ion_tu", 1795700000000, 1),
        ("bus_tu", 1795700300000, 1),
        ("bus_tu", 1795700330000, 0),
    ]
    assert rows[0][4] == str(primary)
    assert duplicates == {str(grok): 1}
    assert gaps(rows) == {("2026-11-26", "bus_tu"): [(1795700000000, 5.0)]}
    assert tree(tmp_path) == before  # nothing written, renamed or touched
