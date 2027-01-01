"""grt-eval --preflight: read-only readiness report for the frozen split (synthetic, no DB/network)."""

from __future__ import annotations

import json
from datetime import date

import pytest

import model.eval.__main__ as cli
import model.eval.harness as harness
from model.contracts import HeldOutArrival
from model.eval.__main__ import main
from model.eval.predictors import BaselinePredictor, GrtPredictor, ScheduleReference
from model.eval.preflight import exit_code, format_preflight, preflight
from model.eval.split import load_spec
from tests.model.test_eval_harness import build_dataset
from tests.model.test_eval_io import write_grt, write_labels

HEALTHY_FIRST = date(2026, 11, 26)
HEALTHY_DAYS = 27  # 26 Nov .. 22 Dec: covers every frozen test date with 7+ train days before


def write_inputs(tmp_path, labels, grt):
    return write_labels(tmp_path / "labels.csv", labels), write_grt(tmp_path / "grt.csv", grt)


def run(capsys, labels_path, grt_path, *extra):
    code = main(["--preflight", "--labels", str(labels_path), "--grt", str(grt_path), *extra])
    out, err = capsys.readouterr()
    return code, out, err


def test_healthy_dataset_is_ready(tmp_path, capsys):
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    code, out, _ = run(capsys, *write_inputs(tmp_path, labels, grt))
    assert code == 0

    # Counts computed independently of the preflight module.
    n_stopped = sum(a.source == "stopped_at" for a in labels)
    ion_uw = sum(a.visit.route_id == "301" and a.visit.stop_name.startswith("University of Waterloo")
                 for a in labels)
    test_days = [d for d in {a.service_date for a in labels} if date(2026, 12, 3) <= d <= date(2026, 12, 22)]
    test_keys = {a.visit.key for a in labels if a.service_date in test_days}
    key_matched = sum((g.version_id, g.trip_id, g.service_date, g.stop_sequence) in test_keys for g in grt)

    assert out.splitlines()[0].startswith("grt-eval PREFLIGHT (read-only")
    assert "frozen_on 2026-12-18" in out and "lead_time_s 600" in out and "grt_max_staleness_s 300" in out
    assert f"  rows: {len(labels)}\n" in out
    assert f"STOPPED_AT label rows: {n_stopped}\n" in out
    assert f"prediction rows (with a delay): {len(grt)}\n" in out
    assert f"key-matched rows (staleness not checked): {key_matched}\n" in out
    assert "2026-11-26 .. 2026-12-22 (27 service dates)" in out
    assert f"scoreable folds: {len(test_days)} of 20 frozen test dates" in out
    n_test = len(test_days)
    ion_line = f"label rows: {ion_uw}  stopped_at rows: {ion_uw}  eligible in scoreable folds: {n_test}"
    assert ion_line in out
    assert "WARNING" not in out
    assert out.rstrip().splitlines()[-1] == "READY: 20 scoreable folds (0 warnings)"
    assert sum(line.endswith("  OK") for line in out.splitlines()) == 20
    assert 30 <= len(out.splitlines()) <= 60


def test_summary_is_json_serializable_and_matches_report():
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    summary = preflight(labels, grt, load_spec())
    json.dumps(summary)
    assert summary["scoreable_folds"] == 20
    assert summary["slices_eligible"]["all"] == 20 * 9
    assert summary["slices_eligible"]["ion_301_uw_station"] == 20
    assert summary["uw_routes"] == ["201", "301"]
    assert format_preflight(summary) == format_preflight(json.loads(json.dumps(summary)))


def test_too_few_train_days_skips_folds_and_exits_1(tmp_path, capsys):
    labels, grt = build_dataset(first=date(2026, 12, 1), n_days=5)  # 1 .. 5 Dec
    code, out, _ = run(capsys, *write_inputs(tmp_path, labels, grt))
    assert code == 1
    for day, train in (("2026-12-03", 2), ("2026-12-04", 3), ("2026-12-05", 4)):
        reason = f"train covers {train} service days, fewer than min_train_days=5"
        assert f"WARNING: fold {day} skipped: {reason}" in out
    assert "scoreable folds: 0 of 20" in out
    assert "WARNING: no scoreable folds" in out
    assert out.rstrip().splitlines()[-1] == "NOT READY: no scoreable folds"


def test_frozen_test_dates_without_labels_are_warned(tmp_path, capsys):
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=20)  # 26 Nov .. 15 Dec
    code, out, _ = run(capsys, *write_inputs(tmp_path, labels, grt))
    assert code == 0
    missing = [f"2026-12-{d}" for d in range(16, 23)]
    for day in missing:
        assert f"WARNING: frozen test date {day} has no stopped_at labels" in out
        lines = out.splitlines()
        assert any(ln.startswith(f"  {day}") and ln.endswith("skipped: no labels") for ln in lines)
    assert "scoreable folds: 13 of 20" in out
    assert "READY: 13 scoreable folds" in out


def test_empty_grt_csv_is_warned(tmp_path, capsys):
    labels, _ = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    code, out, _ = run(capsys, *write_inputs(tmp_path, labels, []))
    assert code == 0
    assert "prediction rows (with a delay): 0" in out
    assert "WARNING: zero GRT rows" in out


def test_grt_rows_matching_no_test_arrival_are_warned():
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    early = [g for g in grt if g.service_date < date(2026, 12, 3)]
    summary = preflight(labels, early, load_spec())
    assert summary["grt"]["key_matched_rows"] == 0
    assert any("zero GRT rows key-match" in w for w in summary["warnings"])


def test_missing_ion_301_at_uw_station_is_warned(tmp_path, capsys):
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    labels = [a for a in labels if not (a.visit.route_id == "301" and a.visit.stop_sequence == 2)]
    code, out, _ = run(capsys, *write_inputs(tmp_path, labels, grt))
    assert code == 0
    assert "label rows: 0  stopped_at rows: 0  eligible in scoreable folds: 0" in out
    assert "WARNING: slice ion_301_uw_station has zero eligible test rows in scoreable folds" in out


def test_holiday_only_scoreable_dates_are_warned():
    labels, grt = build_dataset(first=date(2026, 12, 16), n_days=12)  # 16 .. 27 Dec
    spec = load_spec(overrides={"first_test_date": "2026-12-24", "last_test_date": "2026-12-31"})
    summary = preflight(labels, grt, spec)
    assert summary["holiday_only"] is True
    assert any("every scoreable test date is holiday" in w for w in summary["warnings"])


def test_holiday_only_via_spec_file(tmp_path, capsys):
    labels, grt = build_dataset(first=date(2026, 12, 16), n_days=12)
    spec = load_spec().to_dict() | {"first_test_date": "2026-12-24", "last_test_date": "2026-12-31"}
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec))
    code, out, _ = run(capsys, *write_inputs(tmp_path, labels, grt), "--spec", str(spec_path))
    assert code == 1
    assert "WARNING: every scoreable test date is holiday period" in out
    assert "NOT READY: every scoreable test date is holiday service" in out
    assert str(spec_path) in out


def test_rows_outside_every_period_are_reported():
    labels, grt = build_dataset(first=date(2026, 11, 20), n_days=20)  # 20 .. 24 Nov precede every period
    summary = preflight(labels, grt, load_spec())
    outside_days = 5
    assert summary["labels"]["outside_periods"] == outside_days * 9
    assert summary["grt"]["outside_periods"] == outside_days * 6
    assert any("label rows have service dates outside every spec period" in w for w in summary["warnings"])


def test_no_label_source_rows_exits_1(tmp_path, capsys):
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    labels = [HeldOutArrival(a.visit, a.realized_at, a.observed_at, "stable_dropoff") for a in labels]
    code, out, _ = run(capsys, *write_inputs(tmp_path, labels, grt))
    assert code == 1
    assert "STOPPED_AT label rows: 0" in out
    assert "other sources: stable_dropoff=" in out
    assert "WARNING: labels.csv has no stopped_at rows" in out
    assert out.rstrip().splitlines()[-1] == "NOT READY: no stopped_at label rows"
    assert exit_code(preflight(labels, grt, load_spec())) == 1


@pytest.mark.parametrize(
    "extra",
    [["--out", "{d}/r.json"], ["--markdown", "{d}/r.md"], ["--predictor", "model.gbt:make_predictor"]],
)
def test_preflight_refuses_writing_or_predictor_flags(tmp_path, capsys, extra):
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    paths = write_inputs(tmp_path, labels, grt)
    before = sorted(tmp_path.iterdir())
    code, out, err = run(capsys, *paths, *(e.format(d=tmp_path) for e in extra))
    assert code == 2
    assert out == ""
    assert "trains nothing and writes nothing" in err
    assert sorted(tmp_path.iterdir()) == before


def test_preflight_writes_no_files_and_never_trains(tmp_path, capsys, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("preflight must not train or score")

    monkeypatch.setattr(harness, "run_walkforward", boom)
    monkeypatch.setattr(cli, "run_walkforward", boom)
    monkeypatch.setattr(cli, "history_from", boom)
    monkeypatch.setattr(cli, "load_predictor", boom)
    for cls in (BaselinePredictor, GrtPredictor, ScheduleReference):
        monkeypatch.setattr(cls, "fit", boom)
        monkeypatch.setattr(cls, "predict", boom)

    inputs = tmp_path / "in"
    inputs.mkdir()
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=HEALTHY_DAYS)
    paths = write_inputs(inputs, labels, grt)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    def listing():
        return sorted((p.relative_to(tmp_path), p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))

    before = listing()
    code, out, _ = run(capsys, *paths)
    assert code == 0 and "READY" in out
    assert listing() == before
    assert list(cwd.iterdir()) == []


def test_bad_csv_exits_2(tmp_path, capsys):
    labels, grt = build_dataset(first=HEALTHY_FIRST, n_days=3)
    _, g = write_inputs(tmp_path, labels, grt)
    bad = tmp_path / "bad.csv"
    bad.write_text("version_id,trip_id\n1,x\n")
    code, out, err = run(capsys, bad, g)
    assert code == 2 and out == ""
    assert err.startswith("model.eval: ") and "missing columns" in err
    code, _, err = run(capsys, tmp_path / "missing.csv", g)
    assert code == 2 and err.startswith("model.eval: ")
