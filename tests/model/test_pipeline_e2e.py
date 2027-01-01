"""Stage 5c offline pipeline, end to end on synthetic CSVs (no database, no network, no training).

labels.csv + grt.csv (the shape ``model.eval.export`` writes from a restored backup)
  -> ``python -m model.features.core`` -> features.csv
  -> ``python -m model.eval`` (baseline, GRT and a feature-reading predictor) -> report.json

The feature predictor below is a fixed rule (last trip delay), not a trained model. It reads
features exactly the way the Wed 23 Dec tree will: ``build_feature_row(visit, view)`` at the
visit's own cutoff.
"""

from __future__ import annotations

import csv
import json
from dataclasses import replace
from datetime import timedelta

import pytest

from model.contracts import CORE_ROW_COLUMNS, LEAD_TIME_S, GrtPrediction
from model.eval.__main__ import main as eval_main
from model.eval.io import history_from, load_labels_csv
from model.features.core import _cell, build_feature_row
from model.features.core import main as features_main
from tests.model.test_eval_harness import build_dataset, grt_at
from tests.model.test_eval_io import write_grt, write_labels


class LastTripDelay:
    """Predicts the core feature ``trip_delay_s``; abstains when it is missing."""

    name = "features_last_delay"

    def fit(self, train, history, lead_time_s):
        assert lead_time_s == LEAD_TIME_S
        return self

    def predict(self, visit, view):
        # build_feature_row raises unless view.cutoff is this visit's own cutoff.
        return build_feature_row(visit, view)["trip_delay_s"]


def make_feature_predictor() -> LastTripDelay:
    return LastTripDelay()


def _reject_constant(name: str):
    raise ValueError(f"non-standard JSON constant {name}")


@pytest.fixture
def exported(tmp_path):
    labels, grt = build_dataset(n_days=12)
    # build_dataset leaves seq 3 without GRT, and seq 3 is where trip_delay_s is known by the
    # cutoff; add fresh GRT rows there so all headline predictors share a matched set.
    grt += [grt_at(a, 60, delay=75) for a in labels if a.visit.stop_sequence == 3]
    # GRT rows published after each cutoff, with absurd delays: a leak would move GRT's scores.
    late = [
        GrtPrediction(g.version_id, g.trip_id, g.service_date, g.stop_sequence,
                      g.header_timestamp + timedelta(seconds=LEAD_TIME_S), g.predicted_at, 9999.0)
        for g in grt
    ]
    return {
        "labels": write_labels(tmp_path / "labels.csv", labels),
        "grt": write_grt(tmp_path / "grt.csv", grt),
        "grt_with_late": write_grt(tmp_path / "grt_late.csv", grt + late),
        "n_labels": len(labels),
        "n_grt": len(grt),
    }


def _run_eval(capsys, labels, grt, out):
    rc = eval_main([
        "--labels", str(labels), "--grt", str(grt), "--out", str(out),
        "--predictor", "tests.model.test_pipeline_e2e:make_feature_predictor",
    ])
    capsys.readouterr()
    assert rc == 0
    return json.loads(out.read_text(), parse_constant=_reject_constant)


def test_labels_and_grt_to_features_to_report(tmp_path, capsys, exported):
    # 1. Feature table from labels.csv.
    features = tmp_path / "features.csv"
    assert features_main(["--labels", str(exported["labels"]), "--out", str(features)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["rows"] == exported["n_labels"]
    assert summary["columns"] == list(CORE_ROW_COLUMNS)
    assert summary["lead_time_s"] == LEAD_TIME_S

    with features.open(newline="") as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames) == CORE_ROW_COLUMNS
        rows = list(reader)
    labels = load_labels_csv(exported["labels"])
    assert len(rows) == len(labels)

    # 2. Column alignment: row i is label i's visit, read at scheduled_at - lead.
    for row, a in zip(rows, labels, strict=True):
        v = a.visit
        assert (row["version_id"], row["trip_id"], row["service_date"], row["stop_sequence"]) == (
            str(v.version_id), v.trip_id, v.service_date.isoformat(), str(v.stop_sequence))
        assert row["cutoff"] == (v.scheduled_at - timedelta(seconds=LEAD_TIME_S)).isoformat()
        assert (row["route_id"], row["stop_id"]) == (v.route_id, v.stop_id)
    assert any(r["trip_delay_s"] for r in rows) and any(not r["trip_delay_s"] for r in rows)

    # 3. Zero post-cutoff leakage: each row is unchanged when every label observed after its
    # cutoff is removed from the history.
    for row, a in zip(rows, labels, strict=True):
        cutoff = a.visit.cutoff()
        known = [b for b in labels if b.observed_at <= cutoff]
        rebuilt = build_feature_row(a.visit, history_from(known, []).as_of(cutoff))
        assert {k: _cell(rebuilt[k]) for k in CORE_ROW_COLUMNS} == row

    # 4. Report JSON from the same CSVs, with the feature predictor plugged in.
    report = _run_eval(capsys, exported["labels"], exported["grt"], tmp_path / "report.json")
    assert report["preliminary"] is True
    assert report["predictors"] == ["baseline", "grt", "features_last_delay", "schedule"]
    assert report["lead_time_s"] == LEAD_TIME_S
    assert report["inputs"]["label_rows"] == exported["n_labels"]
    assert report["inputs"]["grt_rows"] == exported["n_grt"]
    totals = report["totals"]
    assert totals["folds_scored"] >= 1
    assert 0 < totals["matched"] <= totals["eligible"]
    for name in report["predictors"]:
        assert 0 <= totals["predictor_coverage"][name]["coverage"] <= 1


def test_grt_rows_after_the_cutoff_change_nothing(tmp_path, capsys, exported):
    clean = _run_eval(capsys, exported["labels"], exported["grt"], tmp_path / "clean.json")
    leaky = _run_eval(capsys, exported["labels"], exported["grt_with_late"], tmp_path / "leaky.json")
    assert leaky["inputs"]["grt_rows"] == 2 * clean["inputs"]["grt_rows"]
    for report in (clean, leaky):
        report.pop("inputs")
        report.pop("generated_at")
    assert leaky == clean


def test_labels_observed_after_the_cutoff_change_no_feature(tmp_path, capsys, exported):
    """Delaying every observed_at past all cutoffs empties trip_delay_s and leaves keys intact."""
    labels = load_labels_csv(exported["labels"])
    hidden = [replace(a, observed_at=a.observed_at + timedelta(days=30)) for a in labels]
    path = write_labels(tmp_path / "hidden.csv", hidden)
    out = tmp_path / "hidden_features.csv"
    assert features_main(["--labels", str(path), "--out", str(out)]) == 0
    capsys.readouterr()
    with out.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(labels)
    assert all(r["trip_delay_s"] == "" and r["stops_since_trip_delay"] == "" for r in rows)
