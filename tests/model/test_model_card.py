"""The Stage 5c model card's result blocks have exactly the shape `grt-eval --markdown` writes.

On Thu 24 Dec the tables in ``data/eval/report.md`` are pasted between the card's
``<!-- BEGIN grt-eval --markdown: ... -->`` / ``<!-- END ... -->`` markers with no reformatting.
These tests render a synthetic report through the real CLI (no DB, no network, no real data) and
check that every marked block in the card matches the generator's headings, table headers,
separators, column counts, row labels and summary-line format, with every value left as ``TBD``.
If ``model/eval/markdown.py`` changes its headers or order, these tests fail until the card is
updated.
"""

from __future__ import annotations

import contextlib
import io
import re
from pathlib import Path

import pytest

from model.eval.__main__ import main as eval_main
from model.eval.markdown import FOLD_HEADERS, SLICE_HEADERS
from tests.model.test_eval_harness import build_dataset
from tests.model.test_eval_io import write_grt, write_labels

CARD = Path(__file__).resolve().parents[2] / "docs" / "model-card-5c.md"
TBD = "TBD"
ROLE_COL = SLICE_HEADERS.index("role")
SUMMARY = re.compile(
    r"^eligible (\S+) · matched (\S+) · matched coverage (\S+) · matched-set fingerprint (\S+)$"
)
SUMMARY_TBD = f"eligible {TBD} · matched {TBD} · matched coverage {TBD} · matched-set fingerprint {TBD}"

# (marker name, first line of the section in report.md, line it stops before)
BLOCKS = (
    ("Setup and totals", "## Setup", "## Slices"),
    ("Slices", "## Slices", "## Folds"),
    ("Folds", "## Folds", "---"),
)


class _TrivialGbt:
    """Stands in for ``model.gbt:make_predictor``: same name, headline role, constant output."""

    name = "gbt"

    def fit(self, train, history, lead_time_s):
        return None

    def predict(self, visit, view) -> float:
        return 0.0


def make_gbt() -> _TrivialGbt:
    return _TrivialGbt()


@pytest.fixture(scope="module")
def generated(tmp_path_factory) -> str:
    """report.md from the real `grt-eval --predictor ... --markdown` path on synthetic data."""
    d = tmp_path_factory.mktemp("card")
    labels, grt = build_dataset(n_days=12)
    lp = write_labels(d / "labels.csv", labels)
    gp = write_grt(d / "grt.csv", grt)
    md = d / "report.md"
    with contextlib.redirect_stdout(io.StringIO()):
        rc = eval_main([
            "--labels", str(lp), "--grt", str(gp),
            "--predictor", f"{__name__}:make_gbt",
            "--out", str(d / "report.json"), "--markdown", str(md),
        ])
    assert rc == 0
    return md.read_text()


@pytest.fixture(scope="module")
def card() -> str:
    return CARD.read_text()


def _card_block(card: str, name: str) -> list[str]:
    begin = f"<!-- BEGIN grt-eval --markdown: {name} -->"
    end = f"<!-- END grt-eval --markdown: {name} -->"
    lines = card.splitlines()
    assert lines.count(begin) == 1 and lines.count(end) == 1, name
    i, j = lines.index(begin), lines.index(end)
    assert i < j
    return _trim(lines[i + 1:j])


def _generated_block(md: str, start: str, stop: str) -> list[str]:
    lines = md.splitlines()
    i = lines.index(start)
    j = lines.index(stop, i + 1)
    return _trim(lines[i:j])


def _trim(lines: list[str]) -> list[str]:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _cells(row: str) -> list[str]:
    assert row.startswith("| ") and row.endswith(" |"), row
    return re.split(r"(?<!\\) \| ", row[2:-2])


def _tables(lines: list[str]) -> list[list[str]]:
    tables, cur = [], []
    for line in [*lines, ""]:
        if line.startswith("|"):
            cur.append(line)
        elif cur:
            tables.append(cur)
            cur = []
    return tables


def _is_body_row(lines: list[str], k: int) -> bool:
    """A table row that is neither a header nor a separator."""
    return (
        lines[k].startswith("|")
        and k >= 2
        and lines[k - 1].startswith("|")
        and lines[k - 2].startswith("|")
    )


def _templated(lines: list[str], keep_role: bool) -> list[str]:
    """The generator's lines with every value replaced by TBD, as the card template shows them."""
    out = []
    for k, line in enumerate(lines):
        if _is_body_row(lines, k):
            cells = _cells(line)
            new = [cells[0]] + [TBD] * (len(cells) - 1)
            if keep_role:
                new[ROLE_COL] = cells[ROLE_COL]
            out.append("| " + " | ".join(new) + " |")
        elif SUMMARY.match(line):
            out.append(SUMMARY_TBD)
        else:
            out.append(line)
    return out


def test_generated_report_has_the_card_predictors(generated):
    """The synthetic run uses the card's predictor names in the CLI's order."""
    rows = _tables(_generated_block(generated, "## Slices", "## Folds"))[0]
    assert [_cells(r)[0] for r in rows[2:]] == ["`baseline`", "`grt`", "`gbt`", "`schedule`"]


@pytest.mark.parametrize(("name", "start", "stop"), BLOCKS)
def test_block_headings_match_generator(card, generated, name, start, stop):
    ours = [line for line in _card_block(card, name) if line.startswith("#")]
    theirs = [line for line in _generated_block(generated, start, stop) if line.startswith("#")]
    assert ours == theirs


@pytest.mark.parametrize(("name", "start", "stop"), BLOCKS)
def test_block_table_headers_and_separators_match(card, generated, name, start, stop):
    ours = _tables(_card_block(card, name))
    theirs = _tables(_generated_block(generated, start, stop))
    assert len(ours) == len(theirs)
    for a, b in zip(ours, theirs, strict=True):
        assert a[0] == b[0]
        assert a[1] == b[1]
        width = len(_cells(b[0]))
        assert all(len(_cells(r)) == width for r in a), a[0]


@pytest.mark.parametrize("name", ["Setup and totals", "Slices"])
def test_block_row_labels_match(card, generated, name):
    start, stop = next((s, e) for n, s, e in BLOCKS if n == name)
    ours = _tables(_card_block(card, name))
    theirs = _tables(_generated_block(generated, start, stop))
    for a, b in zip(ours, theirs, strict=True):
        assert [_cells(r)[0] for r in a[2:]] == [_cells(r)[0] for r in b[2:]], b[0]


def test_slices_block_is_the_generator_shape_with_tbd(card, generated):
    """Heading, intro paragraph, slice order, summary lines, headers, rows and roles all match."""
    theirs = _generated_block(generated, "## Slices", "## Folds")
    assert _card_block(card, "Slices") == _templated(theirs, keep_role=True)


def test_setup_and_totals_block_is_the_generator_shape_with_tbd(card, generated):
    theirs = _generated_block(generated, "## Setup", "## Slices")
    assert _card_block(card, "Setup and totals") == _templated(theirs, keep_role=False)


def test_folds_block_shape(card, generated):
    ours = _card_block(card, "Folds")
    theirs = _generated_block(generated, "## Folds", "---")
    assert [x for k, x in enumerate(ours) if not _is_body_row(ours, k)] == [
        x for k, x in enumerate(theirs) if not _is_body_row(theirs, k)
    ]
    (table,) = _tables(ours)
    assert _cells(table[0]) == list(FOLD_HEADERS)
    assert table[2:], "the template shows at least one fold row"
    for row in table[2:]:
        assert _cells(row) == [TBD] * len(FOLD_HEADERS)


def test_slice_summary_lines_are_tbd(card):
    block = _card_block(card, "Slices")
    summaries = [line for line in block if line.startswith("eligible ")]
    headings = [line for line in block if line.startswith("### Slice ")]
    assert summaries and len(summaries) == len(headings)
    assert all(line == SUMMARY_TBD for line in summaries)


def test_no_result_number_in_the_slices_block(card):
    """Only the predictor name and role cells may hold anything but TBD; no digits anywhere else."""
    block = _card_block(card, "Slices")
    for table in _tables(block):
        assert _cells(table[0]) == list(SLICE_HEADERS)
        for row in table[2:]:
            cells = _cells(row)
            assert cells[ROLE_COL] in {"headline", "reference"}
            for k, cell in enumerate(cells):
                if k not in (0, ROLE_COL):
                    assert cell == TBD, row
    for line in block:
        if line.startswith("#") or line.startswith("|"):
            continue
        assert not re.search(r"\d", line), line


@pytest.mark.parametrize("name", ["Setup and totals", "Folds"])
def test_no_result_number_in_other_blocks(card, name):
    for table in _tables(_card_block(card, name)):
        for row in table[2:]:
            assert all(c == TBD for c in _cells(row)[1:]), row


def test_promotion_decision_still_tbd(card):
    lines = card.splitlines()
    i = lines.index("## Promotion decision")
    section = []
    for line in lines[i + 1:]:
        if line.startswith("## "):
            break
        section.append(line)
    assert TBD in "\n".join(section)


def test_card_keeps_disclaimer_and_eccc_note(card):
    assert "Unofficial student project" in card
    assert "No GRT or Region logos" in card
    assert "Environment and Climate Change Canada (ECCC)" in card
