"""Command line interface.

Exit codes: 0 means fine, 1 means validate found problems, 2 means bad
input or bad usage. A curve in steep contango is a finding, not an error,
so analyse still exits 0.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .analysis import analyse_all, analyse_curve, apply_scenario, interpolate
from .chart import ascii_chart, svg_chart
from .load import find_curve, load_curves
from .model import validate_curve
from .report import render

FORMATS = ["text", "markdown", "csv", "json"]


def default_data_path() -> Path:
    """Find the bundled sample data from the repo root or the package."""
    candidates = [
        Path.cwd() / "data" / "sample_curves.json",
        Path(__file__).resolve().parent.parent / "data" / "sample_curves.json",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="futures-curve-visualiser",
        description=(
            "Look at futures curves: shape, calendar spreads, roll yield, "
            "implied carry and charts. Sample data only, no live prices."
        ),
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="JSON or CSV curve file (default: data/sample_curves.json)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="list the curves in the file")

    analyse = sub.add_parser("analyse", help="analyse one curve, or all of them")
    analyse.add_argument("name", nargs="?", help="commodity name, partial is fine")
    analyse.add_argument("--format", choices=FORMATS, default="text")

    compare = sub.add_parser("compare", help="rank curves by roll yield")
    compare.add_argument("--format", choices=FORMATS, default="text")

    chart = sub.add_parser("chart", help="draw the curves")
    chart.add_argument("name", nargs="?", help="one commodity, or all if omitted")
    chart.add_argument("--format", choices=["ascii", "svg"], default="ascii")
    chart.add_argument(
        "--actual",
        action="store_true",
        help="plot real prices instead of front = 100 (SVG, one curve)",
    )
    chart.add_argument("--output", type=Path, help="write the chart to this file")

    interp = sub.add_parser("interpolate", help="estimate a price between contracts")
    interp.add_argument("name", help="commodity name, partial is fine")
    interp.add_argument("month", help="delivery month, YYYY-MM")
    interp.add_argument("--method", choices=["linear", "log"], default="linear")

    scenario = sub.add_parser("scenario", help="shift a curve and re-analyse it")
    scenario.add_argument("name", help="commodity name, partial is fine")
    scenario.add_argument(
        "--parallel-pct", type=float, default=0.0,
        help="move every price by this percent",
    )
    scenario.add_argument(
        "--steepen-pct-per-year", type=float, default=0.0,
        help="rotate around the front contract, percent per year",
    )
    scenario.add_argument("--format", choices=FORMATS, default="text")

    validate = sub.add_parser("validate", help="check the data for smells")
    validate.add_argument(
        "--jump-warn-pct", type=float, default=25.0,
        help="warn on neighbour jumps bigger than this percent",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        curves = load_curves(args.file or default_data_path())
        if args.command == "list":
            for curve in curves:
                spot = f"spot {curve.spot:,.2f}, " if curve.spot is not None else ""
                print(
                    f"{curve.name}: {curve.currency} per {curve.unit}, "
                    f"as of {curve.as_of}, {spot}"
                    f"{len(curve.contracts)} contracts "
                    f"{curve.front.month} to {curve.back.month}"
                )
            return 0
        if args.command == "analyse":
            chosen = [find_curve(curves, args.name)] if args.name else curves
            print(render(analyse_all(chosen), args.format))
            return 0
        if args.command == "compare":
            print(render(analyse_all(curves), args.format, comparison=True))
            return 0
        if args.command == "chart":
            chosen = [find_curve(curves, args.name)] if args.name else curves
            if args.format == "ascii":
                if args.actual:
                    raise ValueError(
                        "the ASCII chart is normalised only, use --format svg "
                        "for actual prices"
                    )
                output = ascii_chart(chosen)
            else:
                if args.actual and len(chosen) > 1:
                    raise ValueError(
                        "actual prices only make sense for one curve, name it"
                    )
                title = (
                    f"{chosen[0].name} futures curve"
                    if len(chosen) == 1
                    else "Futures curves, front contract = 100"
                )
                output = svg_chart(chosen, normalised=not args.actual, title=title)
            if args.output:
                args.output.write_text(output + "\n", encoding="utf-8")
                print(f"Wrote {args.output}")
            else:
                print(output)
            return 0
        if args.command == "interpolate":
            curve = find_curve(curves, args.name)
            price = interpolate(curve, args.month, args.method)
            print(
                f"{curve.name} {args.month}: {curve.currency} {price:,.4f} "
                f"per {curve.unit} ({args.method} interpolation)"
            )
            return 0
        if args.command == "scenario":
            curve = find_curve(curves, args.name)
            shifted = apply_scenario(
                curve,
                parallel_pct=args.parallel_pct,
                steepen_pct_per_year=args.steepen_pct_per_year,
            )
            before = analyse_curve(curve)
            after = analyse_curve(shifted)
            print(
                f"Scenario: parallel {args.parallel_pct:+.2f}%, steepen "
                f"{args.steepen_pct_per_year:+.2f}% a year. Shape "
                f"{before.shape} to {after.shape}, front roll yield "
                f"{before.front_roll_yield_annualised_pct:+.2f}% to "
                f"{after.front_roll_yield_annualised_pct:+.2f}% annualised."
            )
            print()
            print(render([after], args.format))
            return 0
        if args.command == "validate":
            issues = []
            for curve in curves:
                issues.extend(validate_curve(curve, args.jump_warn_pct))
            if not issues:
                print(f"No problems found in {len(curves)} curves.")
                return 0
            for issue in issues:
                print(f"{issue.severity}: {issue.curve}: {issue.message}")
            return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2  # pragma: no cover
