"""Each watchdog rule pages the webhook once on a test trigger (recorded fixtures)."""

import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from ingest.static_refresh import refresh
from quality.alerts import Pager
from quality.watchdog import (
    RULES,
    Context,
    evaluate,
    missing_vehicles,
    recorder_heartbeat,
    stale_feed,
)
from tests.conftest import calendar_only_zip, needs_db

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EMPTY = FIXTURES / "quality/empty_bus_tu_1795838177072.pb.gz"  # recorded 200 with an empty body
HEADER = 1795650285  # newest header among the recorded 25 Nov fixtures (alerts feed)
FEEDS = ("bus_vp", "bus_tu", "ion_vp", "ion_tu", "alerts")
BUS_VEHICLES = 140  # vehicles in tests/fixtures/bus_vp.pb.gz


def at(seconds_after_header: float) -> datetime:
    return datetime.fromtimestamp(HEADER + seconds_after_header, UTC)


@pytest.fixture
def archive(tmp_path):
    """A read-only-style archive of the recorded 25 Nov snapshots plus a fresh heartbeat."""
    for feed in FEEDS:
        day = tmp_path / "rt" / feed / "2026-11-25"
        day.mkdir(parents=True)
        shutil.copy(FIXTURES / f"{feed}.pb.gz", day / "1795650290000.pb.gz")
    (tmp_path / "heartbeat.json").write_text(json.dumps({"unix_ms": HEADER * 1000, "ok": 5, "total": 5}))
    return tmp_path


def pages(webhook, rule):
    return [(p["status"], p["key"]) for p in webhook.received if p["rule"] == rule]


def run(pager, rule, *passes):
    for alerts in passes:
        pager.update(alerts, {rule})


def test_stale_feed_fires_once(archive, webhook):
    pager = Pager(webhook.url)
    run(
        pager,
        "stale_feed",
        stale_feed(archive, at(60)),
        stale_feed(archive, at(300)),
        stale_feed(archive, at(400)),
    )
    assert sorted(pages(webhook, "stale_feed")) == sorted(("firing", f) for f in FEEDS)


def test_empty_feed_fires_and_a_single_empty_response_does_not(archive, webhook):
    day = archive / "rt/bus_tu/2026-11-25"
    shutil.copy(EMPTY, day / "1795650300000.pb.gz")  # newest bus_tu is empty, older one is fine
    assert stale_feed(archive, at(60)) == []
    (day / "1795650290000.pb.gz").unlink()  # only empty bodies left
    pager = Pager(webhook.url)
    run(pager, "stale_feed", stale_feed(archive, at(60)), stale_feed(archive, at(60)))
    assert pages(webhook, "stale_feed") == [("firing", "bus_tu")]
    assert "no readable snapshot" in webhook.received[0]["message"]


def test_recorder_heartbeat_fires_once(archive, webhook):
    pager = Pager(webhook.url)
    run(
        pager,
        "recorder_heartbeat",
        recorder_heartbeat(archive, at(60)),
        recorder_heartbeat(archive, at(200)),
        recorder_heartbeat(archive, at(260)),
        recorder_heartbeat(archive, at(10)),
    )
    assert pages(webhook, "recorder_heartbeat") == [("firing", str(archive)), ("resolved", str(archive))]
    (archive / "heartbeat.json").unlink()
    assert [a.message.startswith("heartbeat unreadable") for a in recorder_heartbeat(archive, at(0))] == [
        True
    ]


def baseline(pg, vehicles_per_snapshot, days=3):
    """Synthetic vehicle_positions history: 10 snapshots in the fixture's local hour on earlier days."""
    pg.execute(
        """INSERT INTO vehicle_positions (feed_type, header_timestamp, entity_id)
           SELECT 'bus_vp', to_timestamp(%(h)s) - d * interval '1 day' + s * interval '30 seconds', 'v' || v
           FROM generate_series(1, %(days)s) d, generate_series(0, 9) s, generate_series(1, %(n)s) v""",
        {"h": HEADER - 600, "days": days, "n": vehicles_per_snapshot},
    )


@needs_db
def test_missing_vehicles_fires_once_against_a_wide_baseline(pg, archive, webhook):
    baseline(pg, BUS_VEHICLES)  # same as now: quiet
    assert missing_vehicles(pg, archive, at(30)) == []
    pg.execute("TRUNCATE vehicle_positions")
    baseline(pg, BUS_VEHICLES * 3 - 10)  # 140 is under half of 410
    pager = Pager(webhook.url)
    run(
        pager,
        "missing_vehicles",
        missing_vehicles(pg, archive, at(30)),
        missing_vehicles(pg, archive, at(31)),
    )
    assert pages(webhook, "missing_vehicles") == [("firing", "bus_vp")]
    assert webhook.received[0]["details"]["current"] == BUS_VEHICLES


@needs_db
def test_missing_vehicles_waits_for_three_days_of_history(pg, archive):
    baseline(pg, BUS_VEHICLES * 3, days=2)
    assert missing_vehicles(pg, archive, at(30)) == []


@needs_db
def test_every_rule_pages_once_in_one_watchdog_pass(pg, archive, tmp_path, webhook):
    calendar_only_zip(tmp_path / "s/static/bus_static/2026-11-25/1795636605590.zip", date(2026, 11, 28))
    calendar_only_zip(tmp_path / "s/static/ion_static/2026-11-25/1795636605590.zip", date(2028, 7, 3))
    refresh(tmp_path / "s", pg)
    baseline(pg, BUS_VEHICLES * 3)
    pager = Pager(webhook.url)
    for _ in range(2):  # a second pass pages nothing new
        context = Context(pg, archive, at(300))
        pager.update(evaluate(context, sorted(RULES)), set(RULES) | {"watchdog_error"})
    fired = {(p["rule"], p["key"]) for p in webhook.received}
    assert len(webhook.received) == len(fired)
    assert {r for r, _ in fired} == set(RULES)
    assert ("static_expiry", "bus_static") in fired and ("static_expiry", "ion_static") not in fired
