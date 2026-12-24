"""Render a Stage 5c walk-forward report (:func:`model.eval.harness.run_walkforward`) as markdown.

    uv run python -m model.eval.markdown report.json --out report.md
    uv run python -m model.eval.markdown report.md --apply-card docs/model-card-5c.md

:func:`report_to_markdown` is a pure function: it formats the fields already in the report and
never computes a new statistic. Fractions print as percentages with one decimal, seconds with one
decimal, and anything missing (``None``, an absent key, or an empty ``{"n": 0}`` metrics dict) as
``—``. The output is deterministic for a given report, so the tables can be pasted into the model
card as they are.

``--apply-card CARD`` takes a rendered ``report.md`` instead of the JSON and replaces the three
marked blocks of the model card (``Setup and totals``, ``Slices``, ``Folds``) between their
``<!-- BEGIN grt-eval --markdown: NAME -->`` / ``<!-- END ... -->`` lines with the matching
sections of the report, wholesale and unchanged (:func:`apply_report_to_card`). Everything outside
the markers is kept byte for byte, and the marker lines stay. It refuses, without writing, when a
marker is missing, repeated, out of order, nested or malformed, or when a report section is
missing. The card is written atomically (temporary file in the same directory, then rename).
Applying the same report twice gives the same card.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

DASH = "—"

METRIC_COLUMNS: tuple[tuple[str, str, str], ...] = (
    # (header, metrics key, kind)
    ("MAE (s)", "mae_s", "s"),
    ("median AE (s)", "median_ae_s", "s"),
    ("mean error (s)", "mean_error_s", "s"),
    ("late >3 min", "late_gt_3min", "pct"),
    ("early >3 min", "early_gt_3min", "pct"),
    ("late >5 min", "late_gt_5min", "pct"),
    ("early >5 min", "early_gt_5min", "pct"),
)

SLICE_HEADERS = (
    "predictor", "role", "coverage", "n", *(h for h, _, _ in METRIC_COLUMNS), "MAE change vs GRT (%)",
)

FOLD_HEADERS = (
    "fold", "test dates", "period", "train dates", "train days", "train arrivals",
    "eligible", "matched", "skipped",
)


# --- cell formatting ----------------------------------------------------------------------


def _is_num(x: object) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)


def escape(text: object) -> str:
    """Cell text: pipes escaped, newlines folded, empty → dash."""
    if text is None:
        return DASH
    s = str(text).replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    return s if s.strip() else DASH


def fmt_seconds(x: object) -> str:
    return f"{x:.1f}" if _is_num(x) else DASH


def fmt_pct(x: object) -> str:
    """A fraction in [0, 1] as a percentage with one decimal."""
    return f"{x * 100:.1f}%" if _is_num(x) else DASH  # type: ignore[operator]


def fmt_change(x: object) -> str:
    """A value that is already a percentage (signed)."""
    return f"{x:+.1f}%" if _is_num(x) else DASH


def fmt_int(x: object) -> str:
    return str(x) if _is_num(x) else DASH


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = [_row([escape(h) for h in headers]), _row(["---"] * len(headers))]
    for r in rows:
        if len(r) != len(headers):  # pragma: no cover - guarded by construction
            raise AssertionError("table row width differs from its header")
        out.append(_row(r))
    return out


def _span(span: object) -> str:
    if not isinstance(span, dict) or not span.get("first"):
        return DASH
    first, last = span.get("first"), span.get("last")
    days = span.get("service_days")
    text = str(first) if first == last else f"{first} to {last}"
    return escape(f"{text} ({days} service days)" if _is_num(days) else text)


def _names(xs: object) -> str:
    if not isinstance(xs, list | tuple) or not xs:
        return DASH
    return escape(", ".join(f"`{x}`" for x in xs))


# --- sections -----------------------------------------------------------------------------


def _setup(report: dict) -> list[str]:
    totals = report.get("totals") or {}
    lead = report.get("lead_time_s")
    stale = report.get("grt_max_staleness_s")
    rows = [
        ["lead time", f"{lead} s" if _is_num(lead) else DASH],
        ["GRT staleness cap", f"{stale} s" if _is_num(stale) else DASH],
        ["label source", escape(report.get("label_source"))],
        ["headline predictors", _names(report.get("headline_predictors"))],
        ["reference predictors", _names(report.get("reference_predictors"))],
        ["test dates", _span(totals.get("test_dates"))],
        ["train dates", _span(totals.get("train_dates"))],
        ["folds scored / total", f"{fmt_int(totals.get('folds_scored'))} / {fmt_int(totals.get('folds'))}"],
        ["UW routes", _names(report.get("uw_routes"))],
    ]
    if report.get("generated_at"):
        rows.append(["generated at", escape(report["generated_at"])])
    inputs = report.get("inputs")
    if isinstance(inputs, dict):
        for k, v in inputs.items():
            rows.append([escape(f"input: {k}"), escape(f"`{v}`" if isinstance(v, str) else v)])
    return ["## Setup", "", *_table(("setting", "value"), rows), ""]


def _totals(report: dict) -> list[str]:
    t = report.get("totals") or {}
    rows = [
        ["candidates", fmt_int(t.get("candidates"))],
        ["eligible", fmt_int(t.get("eligible"))],
        ["eligible in skipped folds", fmt_int(t.get("eligible_in_skipped_folds"))],
        ["matched", fmt_int(t.get("matched"))],
        ["matched coverage", fmt_pct(t.get("coverage"))],
    ]
    out = ["## Totals", "", *_table(("count", "value"), rows), ""]

    exclusions = t.get("exclusions")
    if isinstance(exclusions, dict) and exclusions:
        out += ["### Exclusions", ""]
        out += _table(("reason", "arrivals"), [[escape(k), fmt_int(v)] for k, v in exclusions.items()])
        out.append("")

    pc = t.get("predictor_coverage")
    if isinstance(pc, dict) and pc:
        out += ["### Predictor coverage (all eligible arrivals)", ""]
        rows = [
            [escape(f"`{n}`"), fmt_int((c or {}).get("predicted")), fmt_pct((c or {}).get("coverage"))]
            for n, c in pc.items()
        ]
        out += _table(("predictor", "predicted", "coverage"), rows)
        out.append("")
    return out


def _slice(name: str, s: dict, report: dict, priority: bool) -> list[str]:
    title = f"### Slice `{name}`" + (" (priority slice)" if priority else "")
    check = s.get("matched_check") or {}
    fp = check.get("fingerprint")
    summary = (
        f"eligible {fmt_int(s.get('eligible'))} · matched {fmt_int(s.get('matched'))} · "
        f"matched coverage {fmt_pct(s.get('coverage'))} · "
        f"matched-set fingerprint {('`' + escape(fp) + '`') if fp else DASH}"
    )
    headline = set(report.get("headline_predictors") or [])
    references = set(report.get("reference_predictors") or [])
    metrics = s.get("metrics") or {}
    coverage = s.get("predictor_coverage") or {}
    change = s.get("mae_change_vs_grt_pct") or {}
    names = list(report.get("predictors") or metrics.keys())
    rows = []
    for n in names:
        m = metrics.get(n) or {}
        empty = not m or not m.get("n")
        role = "headline" if n in headline else "reference" if n in references else DASH
        rows.append([
            escape(f"`{n}`"),
            role,
            fmt_pct((coverage.get(n) or {}).get("coverage")),
            fmt_int(m.get("n")),
            *(DASH if empty else (fmt_seconds if kind == "s" else fmt_pct)(m.get(key))
              for _, key, kind in METRIC_COLUMNS),
            fmt_change(change.get(n)),
        ])
    return [title, "", summary, "", *_table(SLICE_HEADERS, rows), ""]


def _slices(report: dict) -> list[str]:
    slices = report.get("slices") or {}
    priority = report.get("priority_slice")
    out = [
        "## Slices",
        "",
        "Headline metrics are on each slice's matched set (arrivals every headline predictor "
        "predicted). Errors are actual − predicted: positive means the vehicle came later than "
        "predicted. Coverage is each predictor's share of the slice's eligible arrivals.",
        "",
    ]
    order = ([priority] if priority in slices else []) + [n for n in slices if n != priority]
    for name in order:
        out += _slice(name, slices[name] or {}, report, name == priority)
    return out


def _folds(report: dict) -> list[str]:
    rows = []
    for f in report.get("folds") or []:
        first, last = f.get("train_first_date"), f.get("train_last_date")
        train = DASH if not first else escape(first if first == last else f"{first} to {last}")
        rows.append([
            fmt_int(f.get("fold")),
            escape(", ".join(f.get("test_dates") or [])),
            escape(f.get("period")),
            train,
            fmt_int(f.get("train_service_days")),
            fmt_int(f.get("train_arrivals")),
            fmt_int(f.get("eligible")),
            fmt_int(f.get("matched")),
            escape(f.get("skipped")),
        ])
    return ["## Folds", "", *_table(FOLD_HEADERS, rows), ""]


def report_to_markdown(report: dict) -> str:
    """GitHub-flavoured markdown for a walk-forward report. Pure and deterministic."""
    if not isinstance(report, dict):
        raise ValueError("report must be a JSON object")
    title = report.get("title") or "Stage 5c walk-forward evaluation"
    lines = [f"# {escape(title)}", ""]
    if report.get("preliminary"):
        lines += [
            "**PRELIMINARY.** December result; the January 2027 in-term re-evaluation replaces it.",
            "",
        ]
    lines += _setup(report)
    lines += _totals(report)
    lines += _slices(report)
    lines += _folds(report)
    lines += [
        "---",
        "",
        "Unofficial student project, not affiliated with Grand River Transit or the Region of "
        "Waterloo. Data: Grand River Transit open data. Delay is realized minus scheduled time "
        "from stop_times.txt in America/Toronto.",
    ]
    return "\n".join(lines) + "\n"


# --- applying a report to the model card ------------------------------------------------

MARKER_TOOL = "grt-eval --markdown"

# (marker name, first line of the section in report.md, line the section stops before)
CARD_BLOCKS: tuple[tuple[str, str, str], ...] = (
    ("Setup and totals", "## Setup", "## Slices"),
    ("Slices", "## Slices", "## Folds"),
    ("Folds", "## Folds", "---"),
)

# Anything that looks like one of our markers, well-formed or not.
_MARKER_LIKE = re.compile(r"<!--.*\b(BEGIN|END)\b.*grt-eval|<!--\s*(BEGIN|END)\b", re.IGNORECASE)


def begin_marker(name: str) -> str:
    return f"<!-- BEGIN {MARKER_TOOL}: {name} -->"


def end_marker(name: str) -> str:
    return f"<!-- END {MARKER_TOOL}: {name} -->"


def _trim_blank(lines: list[str]) -> list[str]:
    i, j = 0, len(lines)
    while i < j and not lines[i].strip():
        i += 1
    while j > i and not lines[j - 1].strip():
        j -= 1
    return lines[i:j]


def report_sections(report_md: str) -> dict[str, list[str]]:
    """The card blocks' sections of a rendered report, keyed by marker name.

    Each section runs from its start heading up to, not including, the next block's heading (or,
    for Folds, the standalone ``---`` line before the footer). Every start heading must appear
    exactly once and in order, or ``ValueError`` is raised.
    """
    lines = report_md.replace("\r\n", "\n").split("\n")
    out: dict[str, list[str]] = {}
    prev = -1
    for name, start, stop in CARD_BLOCKS:
        hits = [k for k, line in enumerate(lines) if line.rstrip() == start]
        if len(hits) != 1:
            raise ValueError(
                f"report: expected exactly one {start!r} line for block {name!r}, found {len(hits)}"
            )
        i = hits[0]
        if i <= prev:
            raise ValueError(f"report: {start!r} is out of order")
        j = next((k for k in range(i + 1, len(lines)) if lines[k].rstrip() == stop), None)
        if j is None:
            raise ValueError(f"report: block {name!r} has no {stop!r} line after {start!r}")
        body = _trim_blank(lines[i:j])
        for line in body:
            if _MARKER_LIKE.search(line):
                raise ValueError(f"report: block {name!r} contains a marker-like line: {line!r}")
        out[name] = body
        prev = i
    return out


def _card_marker_positions(lines: list[str]) -> list[tuple[int, int]]:
    known = {begin_marker(n) for n, _, _ in CARD_BLOCKS} | {end_marker(n) for n, _, _ in CARD_BLOCKS}
    for k, line in enumerate(lines):
        if _MARKER_LIKE.search(line) and line.strip() not in known:
            raise ValueError(f"card line {k + 1}: malformed or unknown marker: {line.strip()!r}")
        if line.strip() in known and line != line.strip():
            raise ValueError(f"card line {k + 1}: marker must be alone on its line: {line!r}")
    positions = []
    prev_end = -1
    for name, _, _ in CARD_BLOCKS:
        b = [k for k, line in enumerate(lines) if line == begin_marker(name)]
        e = [k for k, line in enumerate(lines) if line == end_marker(name)]
        if len(b) != 1 or len(e) != 1:
            raise ValueError(
                f"card: block {name!r} needs exactly one BEGIN and one END marker "
                f"(found {len(b)} BEGIN, {len(e)} END)"
            )
        i, j = b[0], e[0]
        if not i < j:
            raise ValueError(f"card: block {name!r} has END before BEGIN")
        if i <= prev_end:
            raise ValueError(f"card: block {name!r} overlaps or precedes the block before it")
        positions.append((i, j))
        prev_end = j
    return positions


def apply_report_to_card(card_text: str, report_md: str) -> str:
    """Replace the card's three marked blocks with the matching sections of ``report_md``.

    Pure: lines outside the blocks, and the marker lines themselves, are returned unchanged. Each
    block becomes: BEGIN marker, blank line, the report section, blank line, END marker. Raises
    ``ValueError`` (and changes nothing) if any marker or report section is missing or malformed.
    """
    sections = report_sections(report_md)
    lines = card_text.split("\n")
    positions = _card_marker_positions(lines)
    out: list[str] = []
    cursor = 0
    for (name, _, _), (i, j) in zip(CARD_BLOCKS, positions, strict=True):
        out += lines[cursor:i + 1]
        out += ["", *sections[name], ""]
        cursor = j
    out += lines[cursor:]
    return "\n".join(out)


def write_atomic(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` via a temporary file in the same directory and a rename."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _apply_card(args: argparse.Namespace) -> None:
    card: Path = args.apply_card
    target: Path = args.out or card
    if args.out and args.out.exists() and not args.force:
        raise ValueError(f"{args.out} exists; pass --force to overwrite")
    report_md = args.report.read_text(encoding="utf-8")
    if report_md.lstrip().startswith("{"):
        raise ValueError(
            f"{args.report} looks like JSON; --apply-card takes the rendered report.md "
            "(render it first with --out report.md)"
        )
    card_text = card.read_text(encoding="utf-8")
    new = apply_report_to_card(card_text, report_md)
    if target == card and new == card_text:
        print(f"model.eval.markdown: {card} already matches {args.report}; not rewritten", file=sys.stderr)
        return
    write_atomic(target, new)
    names = ", ".join(n for n, _, _ in CARD_BLOCKS)
    print(f"model.eval.markdown: wrote {target} ({names} from {args.report})", file=sys.stderr)


# --- CLI ----------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m model.eval.markdown",
        description="Render a saved Stage 5c JSON report (python -m model.eval --out) as markdown, "
        "or apply a rendered report.md to the model card's marked blocks (--apply-card).",
    )
    p.add_argument(
        "report", type=Path,
        help="JSON report written by python -m model.eval (with --apply-card: the rendered report.md)",
    )
    p.add_argument(
        "--out", type=Path,
        help="write the markdown here (default: stdout); with --apply-card, write the updated card "
        "here instead of in place",
    )
    p.add_argument("--force", action="store_true", help="overwrite --out if it exists")
    p.add_argument(
        "--apply-card", type=Path, metavar="CARD",
        help="replace the Setup and totals, Slices and Folds blocks of CARD (e.g. "
        "docs/model-card-5c.md) between their BEGIN/END markers with the matching sections of "
        "the report.md given as REPORT; atomic, refuses on missing or malformed markers",
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.apply_card:
            _apply_card(args)
            return 0
        if args.out and args.out.exists() and not args.force:
            raise ValueError(f"{args.out} exists; pass --force to overwrite")
        report = json.loads(args.report.read_text())
        text = report_to_markdown(report)
        if args.out:
            args.out.write_text(text)
        else:
            sys.stdout.write(text)
    except (ValueError, OSError) as e:
        print(f"model.eval.markdown: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())


__all__ = ["apply_report_to_card", "main", "report_sections", "report_to_markdown"]
