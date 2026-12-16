"""Stage 5b baseline v0 on small synthetic fixtures. No database, no network."""

from __future__ import annotations

import csv
import json
from datetime import UTC, date, datetime, timedelta

import pytest

from model import baseline as b

UW = "University Of Waterloo Station - Platform 1"


def arr(day, route="7", stop="S1", hour_local=8, delay=60.0, name="Some Stop"):
    """An arrival scheduled at ``hour_local`` America/Toronto on service date ``day`` (EST, UTC-5)."""
    sched = datetime(day.year, day.month, day.day, hour_local + 5, 0, tzinfo=UTC)
    return b.Arrival(day, route, stop, name, sched, float(delay))


MON = date(2026, 11, 30)  # Monday


def test_day_type_and_toronto_bucket():
    assert b.day_type(date(2026, 12, 5)) == "weekend"
    assert b.day_type(date(2026, 12, 4)) == "weekday"
    # 13:30 UTC is 08:30 in Toronto in December: hourly bucket 8, half-hour bucket 17.
    ts = datetime(2026, 12, 1, 13, 30, tzinfo=UTC)
    assert b.tod_bucket(ts, 60) == 8
    assert b.tod_bucket(ts, 30) == 17


def test_time_split_never_leaks_future_dates():
    rows = [arr(MON + timedelta(days=i)) for i in range(6)]
    cutoff = b.default_cutoff(rows, 2)
    train, test = b.time_split(rows, cutoff)
    assert cutoff == MON + timedelta(days=4)
    assert max(a.service_date for a in train) < min(a.service_date for a in test)
    assert len(train) == 4 and len(test) == 2


def test_default_cutoff_needs_training_days():
    with pytest.raises(ValueError):
        b.default_cutoff([arr(MON)], 1)


def test_mean_per_key_and_fallbacks():
    train = [
        arr(MON, delay=60),
        arr(MON + timedelta(days=1), delay=120),  # same key: mean 90
        arr(MON, hour_local=17, delay=300),  # same route/stop/daytype, other bucket
        arr(MON, route="301", stop="I1", delay=30),
    ]
    m = b.MeanDelayBaseline().fit(train)
    assert m.predict(arr(MON + timedelta(days=2))) == (90.0, "route_stop_tod_daytype")
    # Unseen bucket falls back to (route, stop, daytype): mean of 60, 120, 300.
    assert m.predict(arr(MON, hour_local=12)) == (160.0, "route_stop_daytype")
    # Unseen stop falls back to the route mean.
    assert m.predict(arr(MON, stop="S9")) == (160.0, "route")
    # Weekend has no (route, stop, weekend) entry, so it also uses the route mean.
    assert m.predict(arr(date(2026, 12, 5)))[1] == "route"
    assert m.predict(arr(MON, route="999")) == (pytest.approx(127.5), "global")


def test_fit_requires_training_rows():
    with pytest.raises(ValueError):
        b.MeanDelayBaseline().fit([])


def test_metrics_thresholds():
    actual = [0, 200, -200, 400, -400]
    m = b.metrics(actual, [0] * 5)
    assert m["n"] == 5
    assert m["mae_s"] == 240.0
    assert m["median_ae_s"] == 200.0
    assert m["late_gt_3min"] == 0.4 and m["early_gt_3min"] == 0.4
    assert m["late_gt_5min"] == 0.2 and m["early_gt_5min"] == 0.2
    assert b.metrics([], []) == {"n": 0}


def test_evaluate_slices_ion_and_uw():
    rows = []
    for i in range(4):
        d = MON + timedelta(days=i)
        rows += [
            arr(d, route="301", stop="I1", delay=30 + 10 * i, name=UW),
            arr(d, route="201", stop="B1", delay=100, name=UW),
            arr(d, route="7", stop="S1", delay=50),
        ]
    report = b.evaluate(rows, MON + timedelta(days=3))
    assert report["uw_routes"] == ["201", "301"]
    assert report["train"]["service_days"] == 3 and report["test"]["arrivals"] == 3
    assert report["coverage"]["exact_key_share"] == 1.0
    s = report["slices"]
    assert s["all"]["n"] == 3 and s["ion_301"]["n"] == 1 and s["uw_routes"]["n"] == 2
    assert s["uw_station"]["n"] == 2
    # ION trained on 30, 40, 50 -> predicts 40; actual 60.
    assert s["ion_301"]["mae_s"] == 20.0
    # Explicit UW route list overrides the data-derived one.
    assert b.evaluate(rows, MON + timedelta(days=3), uw_routes={"7"})["slices"]["uw_routes"]["n"] == 1


def test_cli_reads_csv_export(tmp_path, capsys):
    path = tmp_path / "labels.csv"
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(b.COLUMNS)
        for i in range(5):
            d = MON + timedelta(days=i)
            w.writerow([d.isoformat(), "301", "I1", UW, f"{d.isoformat()} 13:00:00+00", 60 * i])
        w.writerow([MON.isoformat(), "301", "I1", UW, f"{MON.isoformat()} 13:00:00+00", ""])  # no label
    out = tmp_path / "report.json"
    assert b.main(["--csv", str(path), "--test-days", "2", "--out", str(out)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report == {**json.loads(out.read_text())}
    assert report["source"] == "csv" and report["test_from"] == "2026-12-03"
    assert report["train"]["arrivals"] == 3 and report["slices"]["ion_301"]["n"] == 2


def test_cli_requires_explicit_source():
    with pytest.raises(SystemExit):
        b.main([])


def test_cli_rejects_naive_timestamps(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text(",".join(b.COLUMNS) + f"\n{MON},7,S1,x,{MON} 08:00:00,10\n")
    with pytest.raises(ValueError, match="UTC offset"):
        b.main(["--csv", str(path)])
