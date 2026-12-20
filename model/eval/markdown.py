"""Render a Stage 5c walk-forward report (:func:`model.eval.harness.run_walkforward`) as markdown.

    uv run python -m model.eval.markdown report.json --out report.md

:func:`report_to_markdown` is a pure function: it formats the fields already in the report and
never computes a new statistic. Fractions print as percentages with one decimal, seconds with one
decimal, and anything missing (``None``, an absent key, or an empty ``{"n": 0}`` metrics dict) as
``—``. The output is deterministic for a given report, so the tables can be pasted into the model
card as they are.
"""

from __future__ import annotations

import argparse
import json
import sys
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


# --- CLI ----------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m model.eval.markdown",
        description="Render a saved Stage 5c JSON report (python -m model.eval --out) as markdown.",
    )
    p.add_argument("report", type=Path, help="JSON report written by python -m model.eval")
    p.add_argument("--out", type=Path, help="write the markdown here (default: stdout)")
    p.add_argument("--force", action="store_true", help="overwrite --out if it exists")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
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


__all__ = ["main", "report_to_markdown"]
