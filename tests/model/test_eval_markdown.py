"""Markdown rendering of the Stage 5c report (synthetic reports only; no DB, no network)."""

from __future__ import annotations

import copy
import json
import re

import pytest

from model.eval.__main__ import main as eval_main
from model.eval.harness import run_walkforward
from model.eval.markdown import DASH, SLICE_HEADERS, escape, fmt_seconds, report_to_markdown
from model.eval.markdown import main as md_main
from model.eval.predictors import BaselinePredictor, GrtPredictor, ScheduleReference
from model.eval.split import load_spec
from tests.model.test_eval_harness import build_dataset, history_of
from tests.model.test_eval_io import write_grt, write_labels


@pytest.fixture(scope="module")
def report() -> dict:
    labels, grt = build_dataset(n_days=12)
    spec = load_spec()
    predictors = [BaselinePredictor(), GrtPredictor(spec.grt_max_staleness_s), ScheduleReference()]
    return run_walkforward(labels, history_of(labels, grt), spec, predictors)


def _section(md: str, heading: str) -> list[str]:
    """Lines of the section starting at ``heading`` up to the next heading."""
    lines = md.splitlines()
    start = lines.index(heading)
    out = []
    for line in lines[start + 1:]:
        if line.startswith("#"):
            break
        out.append(line)
    return out


def _cells(row: str) -> list[str]:
    assert row.startswith("| ") and row.endswith(" |")
    return re.split(r"(?<!\\) \| ", row[2:-2])


def _table_rows(lines: list[str]) -> list[list[str]]:
    rows = [_cells(r) for r in lines if r.startswith("|")]
    return [rows[0]] + rows[2:]  # header + body, skip the --- separator


def _slice_heading(report: dict, name: str) -> str:
    return f"### Slice `{name}`" + (" (priority slice)" if name == report["priority_slice"] else "")


def test_preliminary_banner_and_title(report):
    md = report_to_markdown(report)
    assert md.startswith(f"# {report['title']}\n")
    assert "**PRELIMINARY.**" in md
    not_prelim = report_to_markdown({**report, "preliminary": False})
    assert "**PRELIMINARY.**" not in not_prelim


def test_priority_slice_first_with_every_predictor(report):
    md = report_to_markdown(report)
    headings = [line for line in md.splitlines() if line.startswith("### Slice ")]
    assert headings[0] == _slice_heading(report, report["priority_slice"])
    assert len(headings) == len(report["slices"])
    rows = _table_rows(_section(md, headings[0]))
    assert rows[0] == list(SLICE_HEADERS)
    assert [r[0] for r in rows[1:]] == [f"`{n}`" for n in report["predictors"]]


def test_every_mae_comes_from_the_report(report):
    md = report_to_markdown(report)
    mae_col = SLICE_HEADERS.index("MAE (s)")
    n_col = SLICE_HEADERS.index("n")
    seen = 0
    for name, s in report["slices"].items():
        rows = _table_rows(_section(md, _slice_heading(report, name)))
        for row, pred in zip(rows[1:], report["predictors"], strict=True):
            m = s["metrics"][pred]
            if m["n"]:
                assert row[mae_col] == fmt_seconds(m["mae_s"])
                assert row[n_col] == str(m["n"])
                seen += 1
            else:
                assert row[mae_col] == DASH
    assert seen > 0


def test_empty_slice_renders_dashes(report):
    empty = [n for n, s in report["slices"].items() if s["matched"] == 0]
    assert empty, "the synthetic data should leave some period slice empty"
    md = report_to_markdown(report)
    for name in empty:
        section = _section(md, _slice_heading(report, name))
        summary = "\n".join(section)
        assert "· matched 0 ·" in summary
        if report["slices"][name]["eligible"] == 0:
            assert f"matched coverage {DASH}" in summary
        for row in _table_rows(section)[1:]:
            assert row[SLICE_HEADERS.index("n")] == "0"
            for col in ("MAE (s)", "median AE (s)", "mean error (s)", "late >3 min", "MAE change vs GRT (%)"):
                assert row[SLICE_HEADERS.index(col)] == DASH


def test_pipes_are_escaped(report):
    r = copy.deepcopy(report)
    r["folds"][0]["skipped"] = "bad | reason\nsecond line"
    r["inputs"] = {"labels_csv": "a|b.csv"}
    md = report_to_markdown(r)
    assert "bad \\| reason second line" in md
    assert "a\\|b.csv" in md
    assert escape("x|y") == "x\\|y"
    assert escape(None) == DASH
    fold_rows = _table_rows(_section(md, "## Folds"))
    assert all(len(row) == len(fold_rows[0]) for row in fold_rows)


def test_output_is_deterministic(report):
    assert report_to_markdown(report) == report_to_markdown(copy.deepcopy(report))
    labels, grt = build_dataset(n_days=12)
    spec = load_spec()
    again = run_walkforward(
        labels, history_of(labels, grt), spec,
        [BaselinePredictor(), GrtPredictor(spec.grt_max_staleness_s), ScheduleReference()],
    )
    assert report_to_markdown(again) == report_to_markdown(report)


def test_tables_have_consistent_column_counts(report):
    md = report_to_markdown(report)
    table: list[str] = []
    tables = []
    for line in md.splitlines() + [""]:
        if line.startswith("|"):
            table.append(line)
        elif table:
            tables.append(table)
            table = []
    assert len(tables) >= len(report["slices"]) + 3
    for t in tables:
        widths = {len(_cells(r)) for r in t}
        assert len(widths) == 1, t[0]
        assert set(_cells(t[1])) == {"---"}


def test_folds_table(report):
    rows = _table_rows(_section(report_to_markdown(report), "## Folds"))
    assert len(rows) - 1 == len(report["folds"])
    for row, f in zip(rows[1:], report["folds"], strict=True):
        assert row[0] == str(f["fold"])
        assert row[1] == ", ".join(f["test_dates"])
        assert row[-1] == (f["skipped"] or DASH)


def test_pure_function_does_not_mutate(report):
    before = json.dumps(report, sort_keys=True)
    report_to_markdown(report)
    assert json.dumps(report, sort_keys=True) == before
    with pytest.raises(ValueError):
        report_to_markdown([])  # type: ignore[arg-type]


def test_grt_eval_markdown_flag(tmp_path, capsys):
    labels, grt = build_dataset(n_days=12)
    lp = write_labels(tmp_path / "labels.csv", labels)
    gp = write_grt(tmp_path / "grt.csv", grt)
    base = ["--labels", str(lp), "--grt", str(gp)]

    assert eval_main([*base, "--out", str(tmp_path / "plain.json")]) == 0
    plain_stdout = capsys.readouterr().out
    md_path = tmp_path / "out.md"
    assert eval_main([*base, "--out", str(tmp_path / "with.json"), "--markdown", str(md_path)]) == 0
    with_stdout = capsys.readouterr().out

    plain = json.loads(plain_stdout)
    with_md = json.loads(with_stdout)
    assert json.loads((tmp_path / "with.json").read_text()) == with_md
    for r in (plain, with_md):
        r.pop("generated_at")
    assert with_md == plain

    text = md_path.read_text()
    assert text == report_to_markdown(json.loads((tmp_path / "with.json").read_text()))
    assert "**PRELIMINARY.**" in text and "generated at" in text


def test_markdown_main_refuses_overwrite(tmp_path, capsys, report):
    src = tmp_path / "report.json"
    src.write_text(json.dumps(report))
    out = tmp_path / "report.md"

    assert md_main([str(src), "--out", str(out)]) == 0
    assert out.read_text() == report_to_markdown(report)

    out.write_text("keep me")
    capsys.readouterr()
    assert md_main([str(src), "--out", str(out)]) == 2
    assert "--force" in capsys.readouterr().err
    assert out.read_text() == "keep me"

    assert md_main([str(src), "--out", str(out), "--force"]) == 0
    assert out.read_text() == report_to_markdown(report)

    assert md_main([str(src)]) == 0
    assert capsys.readouterr().out == report_to_markdown(report)


def test_markdown_main_errors_exit_2(tmp_path, capsys):
    assert md_main([str(tmp_path / "missing.json")]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert md_main([str(bad)]) == 2
    listy = tmp_path / "list.json"
    listy.write_text("[]")
    assert md_main([str(listy)]) == 2
    err = capsys.readouterr().err
    assert err.count("model.eval.markdown:") == 3
