"""Delay = predicted - scheduled, with scheduled from stop_times in America/Toronto."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from ingest.static_refresh import refresh
from processor.process import process_snapshot
from tests.conftest import calendar_only_zip, needs_db
from tests.rt import trip_update

TORONTO = ZoneInfo("America/Toronto")
DAYS = st.dates(date(2026, 1, 1), date(2027, 12, 31))
SECONDS = st.integers(0, 30 * 3600)  # GTFS times run past 24:00:00
DB = settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])


def scheduled(service_date: date, seconds: int) -> datetime:
    """GTFS reference: seconds after noon minus 12 h, local time on the service date."""
    noon = datetime(service_date.year, service_date.month, service_date.day, 12, tzinfo=TORONTO)
    # Subtract in UTC: aware arithmetic within one zone is wall-clock and would hide DST shifts.
    return noon.astimezone(UTC) - timedelta(hours=12) + timedelta(seconds=seconds)


def hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


@given(DAYS, SECONDS)
@example(date(2026, 11, 1), 0)
def test_unix_round_trip(day, seconds):
    at = scheduled(day, seconds)
    unix = at.timestamp()
    # Compare instants in UTC: PEP 495 makes ambiguous local times (fall back) never equal across zones.
    assert datetime.fromtimestamp(unix, TORONTO).astimezone(UTC) == at
    assert int(unix - scheduled(day, 0).timestamp()) == seconds


def no_dst_change(day: date) -> bool:
    """The 0-30 h schedule window of this service day sits in one UTC offset."""
    hours = (0, 12 * 3600, 30 * 3600)
    return len({scheduled(day, h).astimezone(TORONTO).utcoffset() for h in hours}) == 1


@given(DAYS.filter(no_dst_change), SECONDS)
def test_times_past_midnight_land_on_the_next_civil_day(day, seconds):
    local = scheduled(day, seconds).astimezone(TORONTO)
    assert local.date() == day + timedelta(days=seconds // 86400)
    assert local.hour * 3600 + local.minute * 60 + local.second == seconds % 86400


@pytest.mark.parametrize(
    "day, hhmmss, utc",
    [
        (date(2026, 11, 28), "25:10:00", datetime(2026, 11, 29, 6, 10, tzinfo=UTC)),  # 01:10 EST next day
        # Fall back, 1 Nov 2026: noon - 12 h is 01:00 EDT, so 00:00:00 is 05:00 UTC (GTFS spec)
        (date(2026, 11, 1), "00:00:00", datetime(2026, 11, 1, 5, 0, tzinfo=UTC)),
        (date(2026, 11, 1), "01:30:00", datetime(2026, 11, 1, 6, 30, tzinfo=UTC)),  # 01:30 EST
        # Spring forward, 14 Mar 2027: noon - 12 h is 23:00 EST the day before
        (date(2027, 3, 14), "03:00:00", datetime(2027, 3, 14, 7, 0, tzinfo=UTC)),  # 03:00 EDT
    ],
)
def test_known_dst_and_overnight_times(day, hhmmss, utc):
    h, m, s = map(int, hhmmss.split(":"))
    assert scheduled(day, h * 3600 + m * 60 + s) == utc


@needs_db
@DB
@given(st.lists(st.tuples(DAYS, SECONDS), min_size=1, max_size=50))
@example(
    [(date(2026, 3, 8), 2 * 3600 + 1800), (date(2026, 11, 1), 1 * 3600 + 1800), (date(2026, 12, 20), 86399)]
)
def test_sql_gtfs_time_matches_reference(pg, pairs):
    got = pg.execute(
        "SELECT gtfs_time(d, s) FROM unnest(%s::date[], %s::int[]) AS u(d, s)",
        ([d for d, _ in pairs], [s for _, s in pairs]),
    ).fetchall()
    assert [row[0] for row in got] == [scheduled(d, s) for d, s in pairs]


@needs_db
@DB
@given(
    st.lists(st.integers(0, 30 * 3600), min_size=2, max_size=4, unique=True).map(sorted),
    st.lists(st.integers(-1800, 3600), min_size=4, max_size=4),
)
def test_processor_delay_identity(pg, tmp_path_factory, stop_seconds, offsets):
    archive = tmp_path_factory.mktemp("static")
    stops = [str(i) for i in range(len(stop_seconds))]
    calendar_only_zip(
        archive / "static/bus_static/2026-11-25/1795636605590.zip",
        date(2026, 12, 20),
        days=40,
        stop_ids=stops,
        times=[hms(s) for s in stop_seconds],
    )
    calendar_only_zip(archive / "static/ion_static/2026-11-25/1795636605590.zip", date(2028, 7, 3))
    pg.execute(
        "TRUNCATE static_versions, routes, stops, trips, stop_times, service_days, stop_arrival_facts,"
        " realized_arrivals, trip_updates CASCADE"
    )
    refresh(archive, pg)
    day = date(2026, 11, 28)
    predicted = [int(scheduled(day, s).timestamp()) + o for s, o in zip(stop_seconds, offsets, strict=False)]
    header = int(datetime(2026, 11, 28, 12, tzinfo=UTC).timestamp())
    process_snapshot(
        pg,
        "bus_tu",
        trip_update(header, "T1", "20261128", [(i + 1, stops[i], p) for i, p in enumerate(predicted)]),
    )
    rows = pg.execute(
        "SELECT stop_sequence, scheduled_at, delay_seconds FROM stop_arrival_facts ORDER BY stop_sequence"
    ).fetchall()
    assert rows == [
        (i + 1, scheduled(day, s), p - int(scheduled(day, s).timestamp()))
        for i, (s, p) in enumerate(zip(stop_seconds, predicted, strict=False))
    ]
