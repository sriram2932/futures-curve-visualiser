"""Text, Markdown, CSV and JSON reports.

Every format carries the same numbers. Text is for reading in a terminal,
Markdown for pasting into notes, CSV and JSON for feeding something else.
"""

from __future__ import annotations

import csv
import io
import json

from .analysis import CurveAnalysis, rank_by_roll_yield

SHAPE_WORDS = {
    "contango": "contango (later contracts cost more)",
    "backwardation": "backwardation (later contracts cost less)",
    "flat": "flat (no real slope either way)",
    "hump": "a hump (rises, then falls)",
    "trough": "a trough (falls, then rises)",
    "mixed": "mixed (the slope changes direction more than once)",
}


def _money(analysis: CurveAnalysis, value) -> str:
    curve = analysis.curve
    return f"{curve.currency} {value:,.2f}" if curve.currency else f"{value:,.2f}"


def _pct(value: float) -> str:
    return f"{value:+.2f}%"


def analysis_text(analysis: CurveAnalysis) -> str:
    curve = analysis.curve
    lines = [
        f"{curve.name} ({curve.currency} per {curve.unit}, as of {curve.as_of})",
        f"Shape: {SHAPE_WORDS[analysis.shape]}",
        f"Front {curve.front.month} at {_money(analysis, curve.front.price)}, "
        f"back {curve.back.month} at {_money(analysis, curve.back.price)}",
        f"Front to back: {_pct(analysis.total_change_pct)} over "
        f"{curve.span_months} months, {_pct(analysis.annualised_slope_pct)} a year",
        f"Roll yield, front into next: {_pct(analysis.front_roll_yield_pct)} "
        f"({_pct(analysis.front_roll_yield_annualised_pct)} annualised)",
        f"Roll yield, average across the curve: "
        f"{_pct(analysis.average_roll_yield_annualised_pct)} annualised",
    ]
    if curve.spot is not None:
        lines.append(
            f"Spot {_money(analysis, curve.spot)}, basis against the front "
            f"{_money(analysis, analysis.basis)} ({_pct(analysis.basis_pct)})"
        )
    lines.append(
        f"Steepest step: {analysis.steepest.from_month} to "
        f"{analysis.steepest.to_month}, {_pct(analysis.steepest.annualised_pct)} a year"
    )
    lines.append("")
    lines.append("Calendar spreads (next minus front for each pair):")
    lines.append(
        f"{'From':<9}{'To':<9}{'Months':>7}{'Change':>12}{'Change %':>11}"
        f"{'Per year':>11}{'Roll yield':>12}"
    )
    for spread in analysis.spreads:
        lines.append(
            f"{spread.from_month:<9}{spread.to_month:<9}{spread.months:>7}"
            f"{spread.change:>12,.2f}{_pct(spread.change_pct):>11}"
            f"{_pct(spread.annualised_pct):>11}"
            f"{_pct(spread.roll_yield_annualised_pct):>12}"
        )
    if curve.spot is not None:
        lines.append("")
        lines.append("Implied carry against spot (whole months, indicative):")
        for point in analysis.carry:
            rate = (
                _pct(point.implied_carry_pct)
                if point.implied_carry_pct is not None
                else "n/a"
            )
            lines.append(
                f"  {point.month}  {point.months_ahead:>3} months ahead  "
                f"{_money(analysis, point.price):>16}  carry {rate} a year"
            )
    lines.append("")
    lines.append(
        "Note: annualised figures compound the step shown. Annualising a "
        "one month seasonal move magnifies it a lot, so read the plain "
        "change percent next to it before trusting the yearly number."
    )
    return "\n".join(lines)


def analysis_markdown(analysis: CurveAnalysis) -> str:
    curve = analysis.curve
    lines = [
        f"## {curve.name}",
        "",
        f"{curve.currency} per {curve.unit}, as of {curve.as_of}. "
        f"Shape: {SHAPE_WORDS[analysis.shape]}.",
        "",
        f"- Front {curve.front.month} at {_money(analysis, curve.front.price)}, "
        f"back {curve.back.month} at {_money(analysis, curve.back.price)}.",
        f"- Front to back {_pct(analysis.total_change_pct)} over "
        f"{curve.span_months} months, {_pct(analysis.annualised_slope_pct)} a year.",
        f"- Roll yield front into next {_pct(analysis.front_roll_yield_pct)} "
        f"({_pct(analysis.front_roll_yield_annualised_pct)} annualised), "
        f"average across the curve "
        f"{_pct(analysis.average_roll_yield_annualised_pct)} annualised.",
    ]
    if curve.spot is not None:
        lines.append(
            f"- Spot {_money(analysis, curve.spot)}, basis "
            f"{_money(analysis, analysis.basis)} ({_pct(analysis.basis_pct)})."
        )
    lines += [
        "",
        "| From | To | Months | Change | Change % | Per year | Roll yield a year |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for spread in analysis.spreads:
        lines.append(
            f"| {spread.from_month} | {spread.to_month} | {spread.months} | "
            f"{spread.change:,.2f} | {_pct(spread.change_pct)} | "
            f"{_pct(spread.annualised_pct)} | "
            f"{_pct(spread.roll_yield_annualised_pct)} |"
        )
    if curve.spot is not None:
        lines += [
            "",
            "| Contract | Months ahead | Price | Implied carry a year |",
            "|---|---:|---:|---:|",
        ]
        for point in analysis.carry:
            rate = (
                _pct(point.implied_carry_pct)
                if point.implied_carry_pct is not None
                else "n/a"
            )
            lines.append(
                f"| {point.month} | {point.months_ahead} | "
                f"{point.price:,.2f} | {rate} |"
            )
    return "\n".join(lines)


def comparison_text(analyses: list[CurveAnalysis]) -> str:
    ranked = rank_by_roll_yield(analyses)
    lines = [
        "Curves ranked by front roll yield for a long position, best first.",
        "Positive means rolling pays you. Negative means rolling costs you.",
        "",
        f"{'Commodity':<18}{'Shape':<16}{'Slope a year':>13}"
        f"{'Front roll':>12}{'Avg roll':>11}",
    ]
    for analysis in ranked:
        lines.append(
            f"{analysis.name:<18}{analysis.shape:<16}"
            f"{_pct(analysis.annualised_slope_pct):>13}"
            f"{_pct(analysis.front_roll_yield_annualised_pct):>12}"
            f"{_pct(analysis.average_roll_yield_annualised_pct):>11}"
        )
    return "\n".join(lines)


def comparison_markdown(analyses: list[CurveAnalysis]) -> str:
    lines = [
        "# Futures curves compared",
        "",
        "Ranked by front roll yield for a long position, best first. "
        "Positive means rolling pays you, negative means it costs you.",
        "",
        "| Commodity | Shape | Front | Back | Slope a year | Front roll yield a year | Average roll yield a year |",
        "|---|---|---|---|---:|---:|---:|",
    ]
    for analysis in rank_by_roll_yield(analyses):
        curve = analysis.curve
        lines.append(
            f"| {curve.name} | {analysis.shape} | "
            f"{curve.front.month} {curve.front.price:,.2f} | "
            f"{curve.back.month} {curve.back.price:,.2f} | "
            f"{_pct(analysis.annualised_slope_pct)} | "
            f"{_pct(analysis.front_roll_yield_annualised_pct)} | "
            f"{_pct(analysis.average_roll_yield_annualised_pct)} |"
        )
    lines.append("")
    lines.append(
        "Sample data only. Prices are made up for learning, not live market "
        "prices, and nothing here is financial advice."
    )
    return "\n".join(lines)


def spreads_csv(analyses: list[CurveAnalysis]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "commodity", "from_month", "to_month", "months", "change",
            "change_pct", "annualised_pct", "roll_yield_pct",
            "roll_yield_annualised_pct",
        ]
    )
    for analysis in analyses:
        for spread in analysis.spreads:
            writer.writerow(
                [
                    analysis.name, spread.from_month, spread.to_month,
                    spread.months, f"{spread.change:.4f}",
                    f"{spread.change_pct:.4f}", f"{spread.annualised_pct:.4f}",
                    f"{spread.roll_yield_pct:.4f}",
                    f"{spread.roll_yield_annualised_pct:.4f}",
                ]
            )
    return buffer.getvalue().rstrip("\n")


def analyses_json(analyses: list[CurveAnalysis]) -> str:
    payload = []
    for analysis in analyses:
        curve = analysis.curve
        payload.append(
            {
                "name": curve.name,
                "unit": curve.unit,
                "currency": curve.currency,
                "as_of": curve.as_of.isoformat(),
                "spot": float(curve.spot) if curve.spot is not None else None,
                "shape": analysis.shape,
                "front": {"month": curve.front.month, "price": float(curve.front.price)},
                "back": {"month": curve.back.month, "price": float(curve.back.price)},
                "total_change_pct": round(analysis.total_change_pct, 4),
                "annualised_slope_pct": round(analysis.annualised_slope_pct, 4),
                "front_roll_yield_pct": round(analysis.front_roll_yield_pct, 4),
                "front_roll_yield_annualised_pct": round(
                    analysis.front_roll_yield_annualised_pct, 4
                ),
                "average_roll_yield_annualised_pct": round(
                    analysis.average_roll_yield_annualised_pct, 4
                ),
                "basis_pct": (
                    round(analysis.basis_pct, 4)
                    if analysis.basis_pct is not None
                    else None
                ),
                "contracts": [
                    {"month": c.month, "price": float(c.price)}
                    for c in curve.contracts
                ],
                "spreads": [
                    {
                        "from_month": s.from_month,
                        "to_month": s.to_month,
                        "months": s.months,
                        "change": float(s.change),
                        "change_pct": round(s.change_pct, 4),
                        "annualised_pct": round(s.annualised_pct, 4),
                        "roll_yield_annualised_pct": round(
                            s.roll_yield_annualised_pct, 4
                        ),
                    }
                    for s in analysis.spreads
                ],
            }
        )
    return json.dumps(payload, indent=2)


def render(analyses: list[CurveAnalysis], fmt: str, comparison: bool = False) -> str:
    if fmt == "json":
        return analyses_json(analyses)
    if fmt == "csv":
        return spreads_csv(analyses)
    if fmt == "markdown":
        if comparison:
            return comparison_markdown(analyses)
        return "\n\n".join(analysis_markdown(a) for a in analyses)
    if fmt == "text":
        if comparison:
            return comparison_text(analyses)
        return "\n\n".join(analysis_text(a) for a in analyses)
    raise ValueError(f"unknown format {fmt!r}")
