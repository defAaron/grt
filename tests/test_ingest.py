import io
import json
import zipfile

import pytest
from google.transit import gtfs_realtime_pb2

from ingest import fetch as fetch_cli
from ingest.parse import DecodeError, summarize_rt, summarize_static
from recorder.recorder import FetchResult


def make_feed(header_ts=1_795_650_000, version="2.0", with_delay=False) -> bytes:
    m = gtfs_realtime_pb2.FeedMessage()
    m.header.gtfs_realtime_version = version
    m.header.timestamp = header_ts
    v = m.entity.add(id="v1").vehicle
    v.trip.route_id = "7"
    v.position.latitude, v.position.longitude = 43.47, -80.54
    m.entity.add(id="v2").vehicle.trip.route_id = "201"  # no position
    tu = m.entity.add(id="t1").trip_update
    tu.trip.trip_id, tu.trip.route_id = "trip-1", "7"
    for seq in (1, 2, 3):
        stu = tu.stop_time_update.add(stop_sequence=seq)
        stu.arrival.time = header_ts + 60 * seq
        if with_delay and seq == 2:
            stu.arrival.delay = 90
    m.entity.add(id="a1").alert.header_text.translation.add(text="detour")
    return m.SerializeToString()


def make_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in files.items():
            zf.writestr(name, body)
    return buf.getvalue()


def test_summarize_rt_counts():
    s = summarize_rt(make_feed(), now_unix=1_795_650_030)
    assert s["entities"] == 4
    assert (s["vehicles"], s["vehicles_with_position"]) == (2, 1)
    assert (s["trip_updates"], s["stop_time_updates"], s["alerts"]) == (1, 3, 1)
    assert s["route_ids"] == 2  # "7" counted once across vehicle + trip update
    assert s["stop_time_updates_with_delay"] == 0
    assert s["header_age_s"] == 30.0
    assert s["gtfs_realtime_version"] == "2.0"


def test_summarize_rt_detects_delay_field():
    assert summarize_rt(make_feed(with_delay=True))["stop_time_updates_with_delay"] == 1


def test_summarize_rt_rejects_garbage():
    with pytest.raises(DecodeError):
        summarize_rt(b"\xff\xff not a protobuf")


def test_summarize_static_calendar_dates_only():
    raw = make_zip(
        {
            "routes.txt": "route_id\n7\n201\n",
            "stops.txt": "stop_id\n1\n2\n3\n",
            "trips.txt": "trip_id\nA\n",
            "stop_times.txt": "trip_id,stop_sequence\nA,1\nA,2\n",
            # exception_type 2 (service removed) must not extend the window
            "calendar_dates.txt": "service_id,date,exception_type\n"
            "wk,20261123,1\nwk,20261220,1\nwk,20261231,2\n",
        }
    )
    s = summarize_static(raw)
    assert (s["routes"], s["stops"], s["trips"], s["stop_times"]) == (2, 3, 1, 2)
    assert (s["service_start"], s["service_end"]) == ("20261123", "20261220")


def test_summarize_static_with_calendar_and_bom():
    raw = make_zip({"calendar.txt": "﻿service_id,start_date,end_date\nx,20260705,20280703\n"})
    s = summarize_static(raw)
    assert (s["service_start"], s["service_end"]) == ("20260705", "20280703")
    assert s["routes"] is None


def test_fetch_cli_writes_raw_and_reports(tmp_path, monkeypatch, capsys):
    feed = make_feed()

    def fake_fetch(name, url, kind, timeout):
        if name == "alerts":
            return FetchResult(name, kind, 1_795_650_000_000, None, None, 10, "TimeoutError: slow")
        return FetchResult(name, kind, 1_795_650_000_000, 200, feed, 5)

    monkeypatch.setattr(fetch_cli, "fetch", fake_fetch)
    code = fetch_cli.main(["--archive", str(tmp_path), "--skip-static", "--json"])
    out = json.loads(capsys.readouterr().out)
    by_feed = {r["feed"]: r for r in out["feeds"]}
    assert code == 1  # the alerts timeout must fail the run
    assert by_feed["bus_tu"]["summary"]["trip_updates"] == 1
    assert by_feed["alerts"]["error"].startswith("TimeoutError")
    assert (tmp_path / by_feed["bus_vp"]["path"]).exists()
    assert "bus_static" not in by_feed
