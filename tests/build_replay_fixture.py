"""Rebuild tests/fixtures/replay from a recorder archive.

    uv run python tests/build_replay_fixture.py ~/grt-archive

Copies a 5.5-minute window of recorded realtime files byte for byte, the ION schedule
as recorded, and a bus schedule trimmed to the trips seen in that window (the full
bus ZIP is 1.9 MB). Each table keeps the recorded rows and columns unchanged.
"""

import argparse
import csv
import gzip
import io
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from ingest.parse import parse_feed

ROOT = Path(__file__).resolve().parent / "fixtures" / "replay"
DAY = "2026-11-28"
WINDOW = (1795873400000, 1795873730000)
STATIC = "2026-11-25/1795636605590.zip"
RT_FEEDS = ("bus_tu", "bus_vp", "ion_tu", "ion_vp")


def table(z, name):
    with z.open(name) as f:
        text = io.TextIOWrapper(f, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        return reader.fieldnames, list(reader)


def write(z, name, fields, rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    z.writestr(name, out.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    archive = parser.parse_args().archive
    shutil.rmtree(ROOT, ignore_errors=True)
    trips = set()
    for feed in RT_FEEDS:
        target = ROOT / "rt" / feed / DAY
        target.mkdir(parents=True)
        for path in sorted((archive / "rt" / feed / DAY).glob("*.pb.gz")):
            if WINDOW[0] <= int(path.name.split(".")[0]) < WINDOW[1]:
                shutil.copyfile(path, target / path.name)
                if feed.startswith("bus"):
                    for e in parse_feed(gzip.decompress(path.read_bytes())).entity:
                        trips.add((e.trip_update if e.HasField("trip_update") else e.vehicle).trip.trip_id)

    ion = ROOT / "static" / "ion_static" / STATIC
    ion.parent.mkdir(parents=True)
    shutil.copyfile(archive / "static" / "ion_static" / STATIC, ion)

    bus = ROOT / "static" / "bus_static" / STATIC
    bus.parent.mkdir(parents=True)
    with ZipFile(archive / "static" / "bus_static" / STATIC) as src, ZipFile(bus, "w", ZIP_DEFLATED) as dst:
        trip_fields, trip_rows = table(src, "trips.txt")
        trip_rows = [r for r in trip_rows if r["trip_id"] in trips]
        services = {r["service_id"] for r in trip_rows}
        write(dst, "trips.txt", trip_fields, trip_rows)
        fields, rows = table(src, "stop_times.txt")
        write(dst, "stop_times.txt", fields, [r for r in rows if r["trip_id"] in trips])
        fields, rows = table(src, "calendar_dates.txt")
        write(dst, "calendar_dates.txt", fields, [r for r in rows if r["service_id"] in services])
        for name in ("agency.txt", "routes.txt", "stops.txt"):
            dst.writestr(name, src.read(name))


if __name__ == "__main__":
    main()
