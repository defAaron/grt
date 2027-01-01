"""CLI: score the baseline, GRT and any plugged-in predictor on the frozen walk-forward split.

    uv run python -m model.eval --labels labels.csv --grt grt.csv --out report.json --markdown report.md
    uv run python -m model.eval --preflight --labels labels.csv --grt grt.csv   # read-only check

See :mod:`model.eval.export` for the two exports (run them against a restored backup or a copy,
never the live database). The report is PRELIMINARY.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from model.contracts import TORONTO
from model.eval.harness import run_walkforward
from model.eval.io import history_from, load_grt_csv, load_labels_csv
from model.eval.markdown import report_to_markdown
from model.eval.predictors import BaselinePredictor, GrtPredictor, ScheduleReference, load_predictor
from model.eval.preflight import exit_code, format_preflight, preflight
from model.eval.split import DEFAULT_SPEC_PATH, load_spec


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m model.eval",
        description="Stage 5c walk-forward evaluation (PRELIMINARY). Scores the mean-delay baseline, "
        "GRT's own predictions and any --predictor on the same arrivals at the frozen lead time, "
        "using only information available by each cutoff. Prints a JSON report.",
        epilog="Export the CSVs from a restored backup or a copy, never the live DB; "
        "see python -m model.eval.export --help (the backup-only export).",
    )
    p.add_argument("--labels", type=Path, required=True, help="labels CSV (arrival_delays + observed_at)")
    p.add_argument("--grt", type=Path, required=True, help="GRT predictions CSV (stop_arrival_facts rows)")
    p.add_argument("--spec", type=Path, default=DEFAULT_SPEC_PATH, help="split spec JSON (default: frozen)")
    p.add_argument(
        "--predictor",
        action="append",
        default=[],
        metavar="MODULE:FACTORY",
        help="extra headline predictor factory, e.g. model.tree:make (repeatable)",
    )
    p.add_argument("--uw-routes", help="comma-separated route_ids; default: routes serving UW Station")
    p.add_argument("--out", type=Path, help="also write the JSON report here")
    p.add_argument("--markdown", type=Path, metavar="PATH", help="also write the report as markdown here")
    p.add_argument(
        "--preflight",
        action="store_true",
        help="read-only check that the CSVs can support the split: trains nothing, writes nothing; "
        "exit 0 if a fold is scoreable, 1 if none is (or all are holiday)",
    )
    return p


def _uw_routes(text: str | None) -> set[str] | None:
    return {r.strip() for r in text.split(",") if r.strip()} if text else None


def _run_preflight(args: argparse.Namespace) -> int:
    if args.out or args.markdown or args.predictor:
        print(
            "model.eval: --preflight trains nothing and writes nothing; "
            "it cannot be combined with --out, --markdown or --predictor",
            file=sys.stderr,
        )
        return 2
    try:
        spec = load_spec(args.spec)
        labels = load_labels_csv(args.labels)
        grt = load_grt_csv(args.grt)
        summary = preflight(labels, grt, spec, _uw_routes(args.uw_routes), spec_path=args.spec)
    except (ValueError, OSError) as e:
        print(f"model.eval: {e}", file=sys.stderr)
        return 2
    print(format_preflight(summary))
    return exit_code(summary)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.preflight:
        return _run_preflight(args)
    try:
        spec = load_spec(args.spec)
        labels = load_labels_csv(args.labels)
        grt = load_grt_csv(args.grt)
        predictors = [
            BaselinePredictor(),
            GrtPredictor(spec.grt_max_staleness_s),
            *(load_predictor(t) for t in args.predictor),
            ScheduleReference(),
        ]
        uw = _uw_routes(args.uw_routes)
        report = run_walkforward(labels, history_from(labels, grt), spec, predictors, uw)
    except (ValueError, OSError) as e:
        print(f"model.eval: {e}", file=sys.stderr)
        return 2
    report["inputs"] = {
        "labels_csv": str(args.labels),
        "label_rows": len(labels),
        "grt_csv": str(args.grt),
        "grt_rows": len(grt),
        "spec": str(args.spec),
    }
    report["generated_at"] = datetime.now(TORONTO).isoformat(timespec="seconds")
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.write_text(text + "\n")
    if args.markdown:
        try:
            args.markdown.write_text(report_to_markdown(report))
        except OSError as e:
            print(f"model.eval: {e}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
