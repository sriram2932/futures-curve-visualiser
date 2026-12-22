"""Run the whole tool over the sample curves in one go.

Usage: python3 scripts/demo.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from futures_curve_visualiser.analysis import analyse_all, analyse_curve, interpolate
from futures_curve_visualiser.chart import ascii_chart
from futures_curve_visualiser.load import find_curve, load_curves
from futures_curve_visualiser.report import render

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    curves = load_curves(ROOT / "data" / "sample_curves.json")
    print("Sample curves only. These prices are made up for learning.")
    print()
    print(render(analyse_all(curves), "text", comparison=True))
    print()
    print(ascii_chart(curves))
    print()
    brent = find_curve(curves, "brent")
    print(render([analyse_curve(brent)], "text"))
    print()
    print(
        "Brent has no May 2027 contract in the sample. Interpolated: "
        f"USD {interpolate(brent, '2027-05'):,.2f} a barrel (linear), "
        f"USD {interpolate(brent, '2027-05', 'log'):,.2f} (log-linear)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
