"""Stage 5c CSV loaders and CLI, end to end on tmp_path CSVs (no database, no network)."""

from __future__ import annotations

import csv
import json
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from model.contracts import GrtPrediction, HeldOutArrival
from model.eval.__main__ import main
from model.eval.io import GRT_COLUMNS, LABEL_COLUMNS, history_from, load_grt_csv, load_labels_csv, parse_ts
from model.eval.split import load_spec
from tests.model.test_eval_harness import build_dataset


def psql_ts(ts: datetime) -> str:
    """Format like psql with TimeZone=UTC: '2026-12-03 15:10:00+00'."""
    return ts.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S") + "+00"


def write_labels(path, labels: list[HeldOutArrival], ts=psql_ts):
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(LABEL_COLUMNS)
        for a in labels:
            v = a.visit
            w.writerow([
                v.version_id, v.trip_id, v.service_date.isoformat(), v.stop_sequence, v.route_id,
                v.stop_id, v.stop_name, ts(v.scheduled_at), ts(a.realized_at), ts(a.observed_at), a.source,
            ])
    return path


def write_grt(path, rows: list[GrtPrediction], extra: list[list] = ()):
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(GRT_COLUMNS)
        for g in rows:
            w.writerow([
                g.version_id, g.trip_id, g.service_date.isoformat(), g.stop_sequence,
                psql_ts(g.header_timestamp), psql_ts(g.predicted_at), int(g.delay_seconds),
            ])
        w.writerows(extra)
    return path


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2026-12-03 15:10:00+00", datetime(2026, 12, 3, 15, 10, tzinfo=UTC)),
        ("2026-12-03 15:10:00.5+00", datetime(2026, 12, 3, 15, 10, 0, 500000, tzinfo=UTC)),
        ("2026-12-03T15:10:00Z", datetime(2026, 12, 3, 15, 10, tzinfo=UTC)),
        ("2026-12-03 10:10:00-05", datetime(2026, 12, 3, 10, 10, tzinfo=timezone(timedelta(hours=-5)))),
        ("2026-12-03T15:10:00+00:00", datetime(2026, 12, 3, 15, 10, tzinfo=UTC)),
    ],
)
def test_parse_ts_accepts_offsets(text, expected):
    assert parse_ts(text, "x") == expected


@pytest.mark.parametrize("text", ["2026-12-03 15:10:00", "2026-12-03", "2026-12-03T15:10:00.123"])
def test_parse_ts_rejects_naive(text):
    with pytest.raises(ValueError, match="UTC offset"):
        parse_ts(text, "scheduled_at")


def test_load_labels_csv_round_trip(tmp_path):
    labels, _ = build_dataset(n_days=2)
    first = labels[0]
    labels[0] = HeldOutArrival(first.visit, first.realized_at, first.observed_at, "stable_dropoff")
    loaded = load_labels_csv(write_labels(tmp_path / "labels.csv", labels))
    assert loaded == labels
    assert loaded[0].source == "stable_dropoff"


def test_load_labels_csv_naive_timestamp_is_a_clear_error(tmp_path):
    labels, _ = build_dataset(n_days=1)
    path = write_labels(tmp_path / "naive.csv", labels, ts=lambda t: t.strftime("%Y-%m-%d %H:%M:%S"))
    with pytest.raises(ValueError, match=r"naive\.csv:2: scheduled_at: .* no UTC offset"):
        load_labels_csv(path)


def test_load_labels_csv_missing_column(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("version_id,trip_id\n1,T\n")
    with pytest.raises(ValueError, match="missing columns"):
        load_labels_csv(path)


def test_load_grt_csv_skips_empty_delay(tmp_path):
    _, grt = build_dataset(n_days=1)
    path = write_grt(
        tmp_path / "grt.csv", grt,
        extra=[[1, "T", "2026-11-26", 1, "2026-11-26 15:00:00+00", "", ""]],
    )
    loaded = load_grt_csv(path)
    assert loaded == grt


def test_history_from_includes_every_label_source(tmp_path):
    labels, grt = build_dataset(n_days=1)
    drop = HeldOutArrival(labels[0].visit, labels[0].realized_at, labels[0].observed_at, "stable_dropoff")
    hist = history_from([drop, *labels[1:]], grt)
    assert {o.source for o in hist.all_observations()} == {"stable_dropoff", "stopped_at"}
    assert len(hist.all_observations()) == len(labels)
    assert len(hist.all_grt_predictions()) == len(grt)


# --- CLI --------------------------------------------------------------------------------


def test_cli_end_to_end(tmp_path, capsys):
    labels, grt = build_dataset()
    lab = write_labels(tmp_path / "labels.csv", labels)
    g = write_grt(tmp_path / "grt.csv", grt)
    out = tmp_path / "report.json"
    code = main([
        "--labels", str(lab), "--grt", str(g), "--out", str(out),
        "--predictor", "tests.model.test_eval_harness:make_x", "--uw-routes", "201, 301",
    ])
    assert code == 0
    printed = json.loads(capsys.readouterr().out)
    written = json.loads(out.read_text())
    assert printed == written
    assert written["preliminary"] is True
    assert written["predictors"] == ["baseline", "grt", "x", "schedule"]
    assert written["headline_predictors"] == ["baseline", "grt", "x"]
    assert written["uw_routes"] == ["201", "301"]
    assert written["inputs"]["label_rows"] == len(labels)
    assert written["inputs"]["grt_rows"] == len(grt)
    generated = datetime.fromisoformat(written["generated_at"])
    assert generated.utcoffset() in (timedelta(hours=-5), timedelta(hours=-4))
    assert written["totals"]["test_dates"]["first"] == date(2026, 12, 3).isoformat()
    assert written["slices"]["ion_301_uw_station"]["matched"] == 3


def test_cli_spec_override_file(tmp_path, capsys):
    labels, grt = build_dataset()
    spec = load_spec().to_dict() | {"first_test_date": "2026-12-05", "last_test_date": "2026-12-05"}
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec))
    code = main([
        "--labels", str(write_labels(tmp_path / "l.csv", labels)),
        "--grt", str(write_grt(tmp_path / "g.csv", grt)),
        "--spec", str(spec_path),
    ])
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert [f["test_dates"] for f in report["folds"]] == [["2026-12-05"]]


def test_cli_exits_2_on_bad_input(tmp_path, capsys):
    labels, grt = build_dataset(n_days=1)
    lab = write_labels(tmp_path / "naive.csv", labels, ts=lambda t: t.strftime("%Y-%m-%d %H:%M:%S"))
    g = write_grt(tmp_path / "grt.csv", grt)
    assert main(["--labels", str(lab), "--grt", str(g)]) == 2
    assert "no UTC offset" in capsys.readouterr().err
    assert main(["--labels", str(tmp_path / "missing.csv"), "--grt", str(g)]) == 2
    good = write_labels(tmp_path / "good.csv", labels)
    assert main(["--labels", str(good), "--grt", str(g), "--predictor", "nope"]) == 2
    assert "pkg.module:factory" in capsys.readouterr().err


def test_cli_help_works_offline(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "PRELIMINARY" in capsys.readouterr().out
