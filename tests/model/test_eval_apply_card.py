"""``python -m model.eval.markdown REPORT.md --apply-card CARD`` (synthetic reports only).

The real ``docs/model-card-5c.md`` is only ever read here; every write goes to a copy in
``tmp_path``. No DB, no network, no real data.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
from pathlib import Path

import pytest

from model.eval.__main__ import main as eval_main
from model.eval.markdown import (
    CARD_BLOCKS,
    apply_report_to_card,
    begin_marker,
    end_marker,
    report_sections,
)
from model.eval.markdown import main as md_main
from tests.model.test_eval_harness import build_dataset
from tests.model.test_eval_io import write_grt, write_labels

CARD = Path(__file__).resolve().parents[2] / "docs" / "model-card-5c.md"
NAMES = [n for n, _, _ in CARD_BLOCKS]


@pytest.fixture(scope="module")
def report_md(tmp_path_factory) -> str:
    """report.md from the real `grt-eval --markdown` path on synthetic data."""
    d = tmp_path_factory.mktemp("apply")
    labels, grt = build_dataset(n_days=12)
    lp = write_labels(d / "labels.csv", labels)
    gp = write_grt(d / "grt.csv", grt)
    md = d / "report.md"
    with contextlib.redirect_stdout(io.StringIO()):
        rc = eval_main([
            "--labels", str(lp), "--grt", str(gp),
            "--out", str(d / "report.json"), "--markdown", str(md),
        ])
    assert rc == 0
    return md.read_text()


@pytest.fixture(scope="module")
def card_text() -> str:
    return CARD.read_text()


@pytest.fixture
def card_copy(tmp_path, card_text) -> Path:
    p = tmp_path / "model-card-5c.md"
    p.write_text(card_text)
    return p


def _block(text: str, name: str) -> list[str]:
    lines = text.split("\n")
    i, j = lines.index(begin_marker(name)), lines.index(end_marker(name))
    return lines[i + 1:j]


def _outside(text: str) -> list[str]:
    """The card's lines with each block's inside removed (marker lines kept)."""
    lines = text.split("\n")
    out, inside = [], False
    for line in lines:
        if line in {end_marker(n) for n in NAMES}:
            inside = False
        if not inside:
            out.append(line)
        if line in {begin_marker(n) for n in NAMES}:
            inside = True
    return out


def _report_from_blocks(text: str) -> str:
    """A report.md whose sections are the card's current blocks, as the generator lays them out."""
    parts = ["# Stage 5c walk-forward evaluation", ""]
    for name in NAMES:
        parts += [*_block(text, name)[1:-1], ""]  # drop the block's padding blank lines
    return "\n".join([*parts, "---", "", "footer", ""])


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# --- pure function ------------------------------------------------------------------------


def test_report_sections_split_like_the_card_describes(report_md):
    s = report_sections(report_md)
    assert list(s) == NAMES
    assert s["Setup and totals"][0] == "## Setup"
    assert "## Totals" in s["Setup and totals"]
    assert "## Slices" not in s["Setup and totals"]
    assert s["Slices"][0] == "## Slices" and "## Folds" not in s["Slices"]
    assert s["Folds"][0] == "## Folds"
    assert "---" not in s["Folds"] and not any("Unofficial" in x for x in s["Folds"])
    for body in s.values():
        assert body[0].strip() and body[-1].strip()  # trimmed


def test_apply_fills_each_block_with_the_report_section(card_text, report_md):
    new = apply_report_to_card(card_text, report_md)
    sections = report_sections(report_md)
    for name in NAMES:
        assert _block(new, name) == ["", *sections[name], ""]
    assert "TBD" not in "\n".join(line for n in NAMES for line in _block(new, n))


def test_apply_keeps_everything_outside_the_markers(card_text, report_md):
    new = apply_report_to_card(card_text, report_md)
    assert _outside(new) == _outside(card_text)
    assert new.endswith("\n") == card_text.endswith("\n")
    for name in NAMES:
        assert new.count(begin_marker(name)) == 1 and new.count(end_marker(name)) == 1


def test_apply_is_idempotent(card_text, report_md):
    once = apply_report_to_card(card_text, report_md)
    assert apply_report_to_card(once, report_md) == once


def test_applying_the_templates_own_blocks_is_a_no_op(card_text):
    """The TBD template is laid out exactly as the helper writes, so a round trip is byte-exact."""
    assert apply_report_to_card(card_text, _report_from_blocks(card_text)) == card_text


def test_a_second_report_replaces_the_first_wholesale(card_text, report_md):
    first = apply_report_to_card(card_text, report_md)
    other = report_md.replace("## Folds\n", "## Folds\n\nextra line\n", 1)
    second = apply_report_to_card(first, other)
    assert "extra line" in _block(second, "Folds")
    assert apply_report_to_card(second, report_md) == first


def test_crlf_report_is_accepted(card_text, report_md):
    assert apply_report_to_card(card_text, report_md.replace("\n", "\r\n")) == apply_report_to_card(
        card_text, report_md
    )


# --- refusals: card markers ---------------------------------------------------------------


def _drop(text: str, line: str) -> str:
    return text.replace(line + "\n", "", 1)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("which", ["begin", "end"])
def test_missing_marker_is_refused(card_text, report_md, name, which):
    marker = begin_marker(name) if which == "begin" else end_marker(name)
    with pytest.raises(ValueError, match=name):
        apply_report_to_card(_drop(card_text, marker), report_md)


@pytest.mark.parametrize("name", NAMES)
def test_duplicate_marker_is_refused(card_text, report_md, name):
    bad = card_text.replace(begin_marker(name), begin_marker(name) + "\n" + begin_marker(name), 1)
    with pytest.raises(ValueError, match="exactly one"):
        apply_report_to_card(bad, report_md)


def test_end_before_begin_is_refused(card_text, report_md):
    b, e = begin_marker("Folds"), end_marker("Folds")
    bad = card_text.replace(b, "@@B@@").replace(e, b).replace("@@B@@", e)
    with pytest.raises(ValueError, match="END before BEGIN"):
        apply_report_to_card(bad, report_md)


def test_blocks_out_of_order_or_nested_are_refused(card_text, report_md):
    # Move the Setup block's END below the Slices BEGIN: the blocks overlap.
    bad = _drop(card_text, end_marker("Setup and totals"))
    bad = bad.replace(begin_marker("Slices"), begin_marker("Slices") + "\n" + end_marker("Setup and totals"))
    with pytest.raises(ValueError, match="overlaps"):
        apply_report_to_card(bad, report_md)


@pytest.mark.parametrize(
    "line",
    [
        "<!-- BEGIN grt-eval --markdown: Setup -->",  # unknown name
        "<!-- BEGIN grt-eval --markdown:Slices -->",  # missing space
        "<!--BEGIN grt-eval --markdown: Slices-->",  # squashed
        "<!-- begin grt-eval --markdown: Folds -->",  # wrong case
        "<!-- END grt-eval: Folds -->",  # wrong tool
        "<!-- BEGIN something else -->",
    ],
)
def test_malformed_marker_is_refused(card_text, report_md, line):
    bad = card_text.replace("## Caveats", line + "\n\n## Caveats", 1)
    with pytest.raises(ValueError, match="malformed or unknown marker"):
        apply_report_to_card(bad, report_md)


def test_indented_marker_is_refused(card_text, report_md):
    bad = card_text.replace(begin_marker("Slices"), "  " + begin_marker("Slices"), 1)
    with pytest.raises(ValueError, match="alone on its line"):
        apply_report_to_card(bad, report_md)


# --- refusals: report sections ------------------------------------------------------------


@pytest.mark.parametrize("heading", ["## Setup", "## Slices", "## Folds"])
def test_missing_report_section_is_refused(card_text, report_md, heading):
    bad = report_md.replace(heading + "\n", "", 1)
    with pytest.raises(ValueError, match="report"):
        apply_report_to_card(card_text, bad)


def test_report_without_footer_rule_is_refused(card_text, report_md):
    bad = report_md.replace("\n---\n", "\n", 1)
    with pytest.raises(ValueError, match="'---'"):
        apply_report_to_card(card_text, bad)


def test_report_with_a_repeated_heading_is_refused(card_text, report_md):
    bad = report_md.replace("## Folds\n", "## Slices\n\n## Folds\n", 1)
    with pytest.raises(ValueError, match="exactly one '## Slices'"):
        apply_report_to_card(card_text, bad)


def test_report_sections_out_of_order_are_refused(card_text, report_md):
    bad = (
        report_md.replace("## Setup\n", "@@\n", 1)
        .replace("## Folds\n", "## Setup\n", 1)
        .replace("@@\n", "## Folds\n", 1)
    )
    with pytest.raises(ValueError, match="report"):
        apply_report_to_card(card_text, bad)


def test_report_containing_a_marker_is_refused(card_text, report_md):
    bad = report_md.replace("## Totals\n", end_marker("Setup and totals") + "\n## Totals\n", 1)
    with pytest.raises(ValueError, match="marker-like"):
        apply_report_to_card(card_text, bad)


# --- CLI ----------------------------------------------------------------------------------


def test_cli_applies_in_place_atomically(card_copy, tmp_path, report_md, capsys):
    rp = tmp_path / "report.md"
    rp.write_text(report_md)
    assert md_main([str(rp), "--apply-card", str(card_copy)]) == 0
    assert card_copy.read_text() == apply_report_to_card(CARD.read_text(), report_md)
    assert "wrote" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["model-card-5c.md", "report.md"]  # no temp left


def test_cli_second_run_is_a_no_op(card_copy, tmp_path, report_md, capsys):
    rp = tmp_path / "report.md"
    rp.write_text(report_md)
    assert md_main([str(rp), "--apply-card", str(card_copy)]) == 0
    before, mtime = _sha(card_copy), card_copy.stat().st_mtime_ns
    capsys.readouterr()
    assert md_main([str(rp), "--apply-card", str(card_copy)]) == 0
    assert _sha(card_copy) == before and card_copy.stat().st_mtime_ns == mtime
    assert "already matches" in capsys.readouterr().err


def test_cli_keeps_the_card_mode(card_copy, tmp_path, report_md):
    card_copy.chmod(0o640)
    rp = tmp_path / "report.md"
    rp.write_text(report_md)
    assert md_main([str(rp), "--apply-card", str(card_copy)]) == 0
    assert card_copy.stat().st_mode & 0o777 == 0o640


def test_cli_refusal_leaves_the_card_untouched(card_copy, tmp_path, report_md, capsys):
    card_copy.write_text(_drop(card_copy.read_text(), end_marker("Slices")))
    before = _sha(card_copy)
    rp = tmp_path / "report.md"
    rp.write_text(report_md)
    assert md_main([str(rp), "--apply-card", str(card_copy)]) == 2
    assert _sha(card_copy) == before
    assert "Slices" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["model-card-5c.md", "report.md"]


def test_cli_refuses_a_json_report(card_copy, tmp_path, capsys):
    rp = tmp_path / "report.json"
    rp.write_text('{"title": "x"}')
    before = _sha(card_copy)
    assert md_main([str(rp), "--apply-card", str(card_copy)]) == 2
    assert _sha(card_copy) == before
    assert "looks like JSON" in capsys.readouterr().err


def test_cli_missing_files_exit_2(card_copy, tmp_path, report_md):
    rp = tmp_path / "report.md"
    rp.write_text(report_md)
    assert md_main([str(tmp_path / "nope.md"), "--apply-card", str(card_copy)]) == 2
    assert md_main([str(rp), "--apply-card", str(tmp_path / "nope-card.md")]) == 2


def test_cli_out_writes_elsewhere_and_respects_force(card_copy, tmp_path, report_md):
    rp = tmp_path / "report.md"
    rp.write_text(report_md)
    before = _sha(card_copy)
    out = tmp_path / "filled.md"
    assert md_main([str(rp), "--apply-card", str(card_copy), "--out", str(out)]) == 0
    assert _sha(card_copy) == before
    assert out.read_text() == apply_report_to_card(card_copy.read_text(), report_md)
    assert md_main([str(rp), "--apply-card", str(card_copy), "--out", str(out)]) == 2
    assert md_main([str(rp), "--apply-card", str(card_copy), "--out", str(out), "--force"]) == 0


def test_the_repo_card_is_never_written(card_text, report_md, tmp_path):
    """Everything above ran against copies; the checked-in card is still the TBD template."""
    assert CARD.read_text() == card_text
    assert "TBD" in "\n".join(_block(card_text, "Slices"))
