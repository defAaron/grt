"""Deploy check (`python -m quality.status`): heartbeat age, expiry dates, test page."""

import json
import time
from datetime import UTC, date, datetime

from quality.status import expiry_status, heartbeat_status, main, send_test_alert

NOW = datetime(2026, 12, 6, 17, 0, tzinfo=UTC)


def beat(tmp_path, seconds_ago):
    unix_ms = int((NOW.timestamp() - seconds_ago) * 1000)
    (tmp_path / "heartbeat.json").write_text(json.dumps({"unix_ms": unix_ms, "ok": 5, "total": 5}))


def test_fresh_and_stale_heartbeat(tmp_path):
    beat(tmp_path, 30)
    fresh = heartbeat_status(tmp_path, NOW)
    assert fresh["ok"] and fresh["age_seconds"] == 30 and fresh["last_cycle"] == {"ok": 5, "total": 5}
    beat(tmp_path, 600)
    assert not heartbeat_status(tmp_path, NOW)["ok"]


def test_heartbeat_with_no_successful_fetch(tmp_path):
    unix_ms = int((NOW.timestamp() - 10) * 1000)
    (tmp_path / "heartbeat.json").write_text(json.dumps({"unix_ms": unix_ms, "ok": 0, "total": 5}))
    status = heartbeat_status(tmp_path, NOW)
    assert not status["ok"] and status["last_cycle"] == {"ok": 0, "total": 5}


def test_missing_heartbeat(tmp_path):
    status = heartbeat_status(tmp_path, NOW)
    assert not status["ok"] and "unreadable" in status["error"]


def test_expiry_shows_service_end():
    today = date(2026, 12, 6)
    status = expiry_status({"bus_static": date(2027, 1, 3), "ion_static": date(2028, 7, 3)}, today)
    assert status["bus_static"] == {"ok": True, "service_end": "2027-01-03", "days_left": 28}
    assert status["ion_static"]["ok"]
    late = expiry_status({"bus_static": date(2027, 1, 3)}, date(2026, 12, 28))
    assert not late["bus_static"]["ok"] and late["bus_static"]["days_left"] == 6
    assert late["ion_static"] == {"ok": False, "service_end": None, "error": "no schedule loaded"}


def test_test_alert_reaches_webhook(webhook):
    assert send_test_alert(webhook.url, NOW)
    (body,) = webhook.received
    assert body["status"] == "test" and body["content"].startswith("[TEST]")


def test_test_alert_without_webhook_fails():
    assert not send_test_alert(None, NOW)
    assert not send_test_alert("http://127.0.0.1:9/unreachable", NOW)


def test_main_exit_code(tmp_path, webhook, monkeypatch, capsys):
    unix_ms = int(time.time() * 1000)
    (tmp_path / "heartbeat.json").write_text(json.dumps({"unix_ms": unix_ms, "ok": 5, "total": 5}))
    monkeypatch.setenv("GRT_ALERT_WEBHOOK", webhook.url)
    assert main(["--archive", str(tmp_path), "--no-db", "--test-alert"]) == 0
    report = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert report["healthy"] and report["test_alert"] == {"webhook_set": True, "delivered": True}
    monkeypatch.delenv("GRT_ALERT_WEBHOOK")
    assert main(["--archive", str(tmp_path), "--no-db", "--test-alert"]) == 1
