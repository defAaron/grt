"""Watchdog rules page a webhook once per state change."""

from datetime import date

from ingest.static_refresh import refresh
from quality.alerts import Alert, Pager
from quality.watchdog import static_expiry, static_service_end
from tests.conftest import calendar_only_zip, needs_db


def test_pager_pages_once_per_transition(webhook):
    pager = Pager(webhook.url)
    alert = Alert("stale_feed", "bus_tu", "header 120 s old")
    pager.update([alert])
    pager.update([alert])  # still firing: no second page
    pager.update([], rules={"other"})  # rule not evaluated this pass: stays firing
    pager.update([], rules={"stale_feed"})
    assert [(p["status"], p["rule"], p["key"]) for p in webhook.received] == [
        ("firing", "stale_feed", "bus_tu"),
        ("resolved", "stale_feed", "bus_tu"),
    ]
    assert webhook.received[0]["content"].startswith("[FIRING] stale_feed bus_tu")


def test_unreachable_webhook_does_not_raise():
    Pager("http://127.0.0.1:9/hook").update([Alert("r", "k", "m")])


@needs_db
def test_static_expiry_fires_within_seven_days(pg, tmp_path, webhook):
    calendar_only_zip(tmp_path / "static/bus_static/2026-11-25/1795636605590.zip", date(2026, 12, 20))
    calendar_only_zip(tmp_path / "static/ion_static/2026-11-25/1795636605590.zip", date(2028, 7, 3))
    assert refresh(tmp_path, pg) == 2
    assert static_service_end(pg) == {"bus_static": date(2026, 12, 20), "ion_static": date(2028, 7, 3)}

    assert static_expiry(pg, date(2026, 11, 30)) == []
    assert static_expiry(pg, date(2026, 12, 12)) == []
    pager = Pager(webhook.url)
    for today in (date(2026, 12, 13), date(2026, 12, 14)):
        pager.update(static_expiry(pg, today), {"static_expiry"})
    assert [(p["status"], p["key"], p["details"]["days_left"]) for p in webhook.received] == [
        ("firing", "bus_static", 7)
    ]
    (expired,) = static_expiry(pg, date(2026, 12, 21))
    assert expired.details["days_left"] == -1 and "expired" in expired.message


@needs_db
def test_static_expiry_fires_when_nothing_is_loaded(pg):
    assert {a.key for a in static_expiry(pg, date(2026, 11, 30))} == {"bus_static", "ion_static"}
