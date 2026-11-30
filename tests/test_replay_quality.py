"""Replay the committed fixture pack against expired schedules and stale or empty feeds."""

import csv
import io
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

from ingest.static_refresh import refresh
from processor.__main__ import replay
from quality.watchdog import stale_feed, static_expiry
from tests.conftest import needs_db
from tests.test_delay_properties import scheduled

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPLAY = FIXTURES / "replay"
DAY = "2026-11-28"
BUS_ZIP = "static/bus_static/2026-11-25/1795636605590.zip"
ION_ZIP = "static/ion_static/2026-11-25/1795636605590.zip"
LAST_HEADER = 1795873724  # roughly the newest header in the replay window

pytestmark = needs_db


def expired_copy(src: Path, dst: Path, last_day=date(2026, 11, 20)) -> Path:
    """The recorded bus schedule with calendar_dates moved to 1-20 Nov, so it is past its end on 28 Nov."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(src) as zin, ZipFile(dst, "w") as zout:
        for name in zin.namelist():
            if name != "calendar_dates.txt":
                zout.writestr(name, zin.read(name))
        services = {
            r["service_id"] for r in csv.DictReader(io.TextIOWrapper(zin.open("trips.txt"), "utf-8-sig"))
        }
        days = [last_day - timedelta(days=n) for n in range(20)]
        zout.writestr(
            "calendar_dates.txt",
            "service_id,date,exception_type\n"
            + "".join(f"{s},{d:%Y%m%d},1\n" for s in sorted(services) for d in days),
        )
    return dst


def archive_with(tmp_path, *statics):
    """The recorded RT window plus the given (relative path, source zip) schedules."""
    shutil.copytree(REPLAY / "rt", tmp_path / "rt")
    for rel, src in statics:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, tmp_path / rel)
    return tmp_path


def fact_counts(pg):
    return dict(pg.execute("SELECT feed_type, count(*) FROM stop_arrival_facts GROUP BY 1").fetchall())


def outside_window(pg):
    return pg.execute(
        """SELECT (SELECT count(*) FROM stop_arrival_facts f JOIN static_versions v USING (version_id)
                   WHERE f.service_date NOT BETWEEN v.service_start AND v.service_end
                      OR v.first_seen > f.header_timestamp)
                + (SELECT count(*) FROM realized_arrivals r JOIN static_versions v USING (version_id)
                   WHERE r.service_date NOT BETWEEN v.service_start AND v.service_end)"""
    ).fetchone()[0]


def test_expired_bus_schedule_is_never_joined(pg, tmp_path):
    expired = expired_copy(REPLAY / BUS_ZIP, tmp_path / "zips/expired.zip")
    archive = archive_with(tmp_path / "a", (BUS_ZIP, expired), (ION_ZIP, REPLAY / ION_ZIP))
    assert refresh(archive, pg) == 2
    assert static_expiry(pg, date(2026, 11, 28))[0].details["days_left"] == -8  # the rule sees it expired

    replay(pg, archive, [DAY])
    counts = fact_counts(pg)
    assert "bus_tu" not in counts and counts["ion_tu"] > 0
    assert pg.execute(
        """SELECT count(*) FROM realized_arrivals r JOIN static_versions v USING (version_id)
           WHERE v.feed_type = 'bus_static'"""
    ).fetchone() == (0,)
    assert (
        pg.execute("SELECT count(*) FROM trip_updates WHERE feed_type = 'bus_tu'").fetchone()[0] > 0
    )  # raw kept
    assert outside_window(pg) == 0


def test_newer_expired_version_does_not_replace_the_one_in_effect(pg, tmp_path):
    expired = expired_copy(REPLAY / BUS_ZIP, tmp_path / "zips/expired.zip")
    archive = archive_with(
        tmp_path / "a",
        (BUS_ZIP, REPLAY / BUS_ZIP),
        ("static/bus_static/2026-11-26/1795700000000.zip", expired),  # seen later, window ends 20 Nov
        (ION_ZIP, REPLAY / ION_ZIP),
    )
    assert refresh(archive, pg) == 3
    replay(pg, archive, [DAY])
    versions = pg.execute(
        """SELECT DISTINCT v.first_seen FROM stop_arrival_facts f JOIN static_versions v USING (version_id)
           WHERE f.feed_type = 'bus_tu'"""
    ).fetchall()
    assert versions == [(datetime.fromtimestamp(1795636605.590, UTC),)]
    assert outside_window(pg) == 0


def test_recorded_empty_response_is_skipped_and_stale_feed_fires(pg, tmp_path):
    archive = archive_with(tmp_path / "a", (BUS_ZIP, REPLAY / BUS_ZIP), (ION_ZIP, REPLAY / ION_ZIP))
    shutil.copy(
        FIXTURES / "quality/empty_bus_tu_1795838177072.pb.gz",
        archive / "rt/bus_tu" / DAY / "1795873729000.pb.gz",
    )
    refresh(archive, pg)
    counts = replay(pg, archive, [DAY])
    assert dict(counts) == {"bus_tu": 11, "bus_vp": 11, "ion_tu": 11, "ion_vp": 11, "empty": 1}

    now = datetime.fromtimestamp(LAST_HEADER, UTC)
    assert {a.key for a in stale_feed(archive, now + timedelta(seconds=30))} == {
        "alerts"
    }  # no alerts feed here
    assert {a.key for a in stale_feed(archive, now + timedelta(seconds=300))} == {
        "bus_tu",
        "bus_vp",
        "ion_tu",
        "ion_vp",
        "alerts",
    }


# (feed, header, trip, static sequence, predicted unix, delay s) observed in the recorded window
KNOWN = [
    ("bus_tu", 1795873406, "4226024", 23, 1795877397, -3),
    ("bus_tu", 1795873406, "4226024", 24, 1795877520, 0),
    ("ion_tu", 1795873408, "320", 11, 1795874865, 0),
    ("ion_tu", 1795873408, "320", 13, 1795875205, 0),
]


def scheduled_from_zip(zip_path, trip, seq, day):
    with ZipFile(zip_path) as z:
        for row in csv.DictReader(io.TextIOWrapper(z.open("stop_times.txt"), "utf-8-sig")):
            if row["trip_id"] == trip and int(row["stop_sequence"]) == seq:
                h, m, s = map(int, (row["arrival_time"] or row["departure_time"]).split(":"))
                return scheduled(day, h * 3600 + m * 60 + s)
    raise LookupError((trip, seq))


def test_fixture_pack_counts_and_known_delays(pg):
    refresh(REPLAY, pg)
    replay(pg, REPLAY, [DAY])
    counts = {
        t: pg.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        for t in ("trip_updates", "vehicle_positions", "stop_arrival_facts", "realized_arrivals")
    }
    assert counts == {
        "trip_updates": 3045,
        "vehicle_positions": 1212,
        "stop_arrival_facts": 71838,
        "realized_arrivals": 360,
    }
    for feed, header, trip, seq, predicted, delay in KNOWN:
        zip_path = REPLAY / (BUS_ZIP if feed == "bus_tu" else ION_ZIP)
        sched = scheduled_from_zip(zip_path, trip, seq, date(2026, 11, 28))
        assert predicted - int(sched.timestamp()) == delay  # independent of the database
        assert pg.execute(
            """SELECT extract(epoch FROM predicted_at)::bigint, delay_seconds FROM stop_arrival_facts
               WHERE feed_type = %s AND header_timestamp = to_timestamp(%s) AND trip_id = %s
                 AND stop_sequence = %s""",
            (feed, header, trip, seq),
        ).fetchone() == (predicted, delay)
