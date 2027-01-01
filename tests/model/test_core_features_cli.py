"""Stage 5c core feature CLI, end to end on synthetic tmp_path CSVs (no database, no network)."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from model.contracts import CORE_ROW_COLUMNS, LEAD_TIME_S, HeldOutArrival
from model.eval.io import history_from, load_labels_csv
from model.features.core import build_feature_table, main, write_feature_csv
from tests.model.test_eval_harness import build_dataset, make_label
from tests.model.test_eval_io import write_labels

REPO_ROOT = Path(__file__).resolve().parents[2]
DAY = date(2026, 12, 2)


def run(tmp_path, labels: list[HeldOutArrival], name: str = "features.csv", *extra: str):
    lab = write_labels(tmp_path / f"{name}.labels.csv", labels)
    out = tmp_path / name
    return main(["--labels", str(lab), "--out", str(out), *extra]), lab, out


def read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or ()), list(reader)


def test_cli_matches_in_memory_table_byte_for_byte(tmp_path, capsys):
    labels, _ = build_dataset(n_days=3)
    code, lab, out = run(tmp_path, labels)
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary == {
        "rows": len(labels),
        "columns": list(CORE_ROW_COLUMNS),
        "lead_time_s": LEAD_TIME_S,
        "labels_csv": str(lab),
        "out": str(out),
    }
    header, rows = read_rows(out)
    assert header == list(CORE_ROW_COLUMNS)
    assert len(rows) == len(labels)

    loaded = load_labels_csv(lab)
    ref = tmp_path / "ref.csv"
    table = build_feature_table([a.visit for a in loaded], history_from(loaded, []), LEAD_TIME_S)
    write_feature_csv(table, ref)
    assert out.read_bytes() == ref.read_bytes()

    for a, row in zip(labels, rows, strict=True):
        v = a.visit
        assert (row["trip_id"], row["stop_sequence"]) == (v.trip_id, str(v.stop_sequence))
        cutoff = v.scheduled_at - timedelta(seconds=LEAD_TIME_S)
        assert datetime.fromisoformat(row["cutoff"]) == cutoff
    assert not (tmp_path / "features.csv.partial").exists()


def _trip(seq2_lag: float) -> list[HeldOutArrival]:
    """seq 1 is 40 s late and seen 30 s later; seq 2 arrives 300 s early, seen after ``seq2_lag``.

    Stops are 10 min apart, so seq 3's cutoff (600 s lead) equals seq 2's scheduled time.
    """
    return [
        make_label(DAY, "7", 1, delay=40),
        make_label(DAY, "7", 2, delay=-300, lag=seq2_lag),
        make_label(DAY, "7", 3, delay=90),
    ]


def test_label_observed_after_cutoff_is_ignored_through_the_cli(tmp_path):
    # seq 2 realized 300 s before seq 3's cutoff; observed exactly at it, it counts ...
    code, _, out = run(tmp_path, _trip(seq2_lag=300), "on_time.csv")
    assert code == 0
    seq3 = read_rows(out)[1][2]
    assert (seq3["trip_delay_s"], seq3["stops_since_trip_delay"]) == ("-300.0", "1")

    # ... observed one second after it, seq 3 falls back to seq 1's delay.
    code, _, out = run(tmp_path, _trip(seq2_lag=301), "late.csv")
    assert code == 0
    seq3 = read_rows(out)[1][2]
    assert (seq3["trip_delay_s"], seq3["stops_since_trip_delay"]) == ("40.0", "2")


def test_extra_post_cutoff_labels_on_other_trips_do_not_change_rows(tmp_path):
    labels, _ = build_dataset(n_days=2)
    code, _, base = run(tmp_path, labels, "base.csv")
    assert code == 0
    later = [make_label(DAY, "7", s, delay=600, lag=3600, trip="other") for s in (1, 2, 3)]
    code, _, more = run(tmp_path, labels + later, "more.csv")
    assert code == 0
    base_lines = base.read_text().splitlines()
    more_lines = more.read_text().splitlines()
    assert more_lines[: len(base_lines)] == base_lines
    assert len(more_lines) == len(base_lines) + len(later)


def test_refuses_to_overwrite_without_force(tmp_path, capsys):
    labels, _ = build_dataset(n_days=1)
    out = tmp_path / "features.csv"
    out.write_text("keep me\n")
    code, _, _ = run(tmp_path, labels)
    assert code == 2
    assert out.read_text() == "keep me\n"
    err = capsys.readouterr().err
    assert err.startswith("model.features: ") and "--force" in err

    code, _, _ = run(tmp_path, labels, "features.csv", "--force")
    assert code == 0
    assert read_rows(out)[0] == list(CORE_ROW_COLUMNS)


def test_missing_labels_file_exits_2(tmp_path, capsys):
    out = tmp_path / "features.csv"
    code = main(["--labels", str(tmp_path / "nope.csv"), "--out", str(out)])
    assert code == 2
    assert capsys.readouterr().err.startswith("model.features: ")
    assert not out.exists()


def test_missing_column_exits_2(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("version_id,trip_id\n1,T\n")
    out = tmp_path / "features.csv"
    code = main(["--labels", str(bad), "--out", str(out)])
    assert code == 2
    assert "missing columns" in capsys.readouterr().err
    assert not out.exists()
    assert not (tmp_path / "features.csv.partial").exists()


def test_module_help_runs():
    for module in ("model.features.core", "model.features"):
        res = subprocess.run(
            [sys.executable, "-m", module, "--help"], cwd=REPO_ROOT, capture_output=True, text=True
        )
        assert res.returncode == 0, res.stderr
        assert "--labels" in res.stdout
