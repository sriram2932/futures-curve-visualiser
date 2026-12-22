"""Charts with no dependencies: an ASCII plot for the terminal and an
SVG file you can open in a browser or drop into a report.

Both plot price against months from the front contract. Normalised mode
sets every front contract to 100, which is the only fair way to put gold
and natural gas on one set of axes. Actual mode plots real prices and
only makes sense for one commodity at a time.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from .analysis import normalised_points
from .model import Curve, months_between

COLOURS = ["#0f766e", "#b45309", "#1d4ed8", "#be123c", "#6d28d9", "#15803d", "#0e7490", "#a21caf"]
MARKERS = ["*", "+", "o", "x", "#", "@", "%", "&"]


def _series(curves: list[Curve], normalised: bool) -> list[tuple[str, list[tuple[int, float]]]]:
    series = []
    for curve in curves:
        if normalised:
            points = normalised_points(curve)
        else:
            points = [
                (months_between(curve.front.month, c.month), float(c.price))
                for c in curve.contracts
            ]
        series.append((curve.name, points))
    return series


def ascii_chart(curves: list[Curve], width: int = 64, height: int = 16) -> str:
    """Normalised ASCII chart, front contract = 100 for every curve."""
    if width < 20 or height < 5:
        raise ValueError("chart is too small to read, use at least 20 by 5")
    series = _series(curves, normalised=True)
    max_x = max(x for _, points in series for x, _ in points)
    values = [y for _, points in series for _, y in points]
    low, high = min(values), max(values)
    if high - low < 1e-9:
        high = low + 1.0
    grid = [[" "] * width for _ in range(height)]
    for index, (_, points) in enumerate(series):
        marker = MARKERS[index % len(MARKERS)]
        # Draw line segments by sampling between contracts, then mark the
        # actual contract points with the marker character.
        sampled: list[tuple[float, float]] = []
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            steps = max(1, int((x2 - x1) / max_x * width))
            for step in range(steps):
                share = step / steps
                sampled.append((x1 + share * (x2 - x1), y1 + share * (y2 - y1)))
        sampled.append(points[-1])
        for x, y in sampled:
            col = int(x / max_x * (width - 1)) if max_x else 0
            row = int((high - y) / (high - low) * (height - 1))
            if grid[row][col] == " ":
                grid[row][col] = "."
        for x, y in points:
            col = int(x / max_x * (width - 1)) if max_x else 0
            row = int((high - y) / (high - low) * (height - 1))
            grid[row][col] = marker
    lines = ["Price with the front contract set to 100. Months from front on the x axis."]
    for row_index, row in enumerate(grid):
        value = high - row_index / (height - 1) * (high - low)
        lines.append(f"{value:7.1f} |" + "".join(row))
    lines.append("        +" + "-" * width)
    lines.append(f"        0{' ' * (width - len(str(max_x)) - 1)}{max_x} months")
    lines.append("")
    for index, (name, _) in enumerate(series):
        lines.append(f"  {MARKERS[index % len(MARKERS)]}  {name}")
    return "\n".join(lines)


def svg_chart(
    curves: list[Curve],
    normalised: bool = True,
    width: int = 900,
    height: int = 520,
    title: str = "Futures curves",
) -> str:
    if width < 320 or height < 240:
        raise ValueError("SVG is too small to read, use at least 320 by 240")
    series = _series(curves, normalised)
    left, right, top, bottom = 70, 170, 50, 60
    plot_w = width - left - right
    plot_h = height - top - bottom
    max_x = max(x for _, points in series for x, _ in points) or 1
    values = [y for _, points in series for _, y in points]
    low, high = min(values), max(values)
    pad = (high - low) * 0.08 or 1.0
    low -= pad
    high += pad

    def px(x: float) -> float:
        return left + x / max_x * plot_w

    def py(y: float) -> float:
        return top + (high - y) / (high - low) * plot_h

    y_label = "Price, front contract = 100" if normalised else "Price"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">',
        f"<title>{escape(title)}</title>",
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{left}" y="30" font-family="sans-serif" font-size="18" '
        f'font-weight="bold" fill="#111827">{escape(title)}</text>',
    ]
    # Horizontal gridlines, five of them, with value labels.
    for step in range(5):
        value = low + step / 4 * (high - low)
        y = py(value)
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
            'stroke="#e5e7eb" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-family="sans-serif" font-size="12" fill="#374151">{value:.1f}</text>'
        )
    # Vertical gridlines every six months.
    month = 0
    while month <= max_x:
        x = px(month)
        parts.append(
            f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + plot_h}" '
            'stroke="#f3f4f6" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{x:.1f}" y="{top + plot_h + 20}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="12" fill="#374151">{month}</text>'
        )
        month += 6
    parts.append(
        f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" '
        f'y2="{top + plot_h}" stroke="#9ca3af"/>'
    )
    parts.append(
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" stroke="#9ca3af"/>'
    )
    parts.append(
        f'<text x="{left + plot_w / 2:.0f}" y="{height - 12}" text-anchor="middle" '
        'font-family="sans-serif" font-size="13" fill="#111827">'
        "Months from front contract</text>"
    )
    parts.append(
        f'<text x="18" y="{top + plot_h / 2:.0f}" text-anchor="middle" '
        f'transform="rotate(-90 18 {top + plot_h / 2:.0f})" '
        'font-family="sans-serif" font-size="13" fill="#111827">'
        f"{escape(y_label)}</text>"
    )
    if normalised:
        y = py(100.0)
        if top <= y <= top + plot_h:
            parts.append(
                f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
                'stroke="#9ca3af" stroke-width="1" stroke-dasharray="4 4"/>'
            )
    for index, (name, points) in enumerate(series):
        colour = COLOURS[index % len(COLOURS)]
        coords = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in points)
        parts.append(
            f'<polyline points="{coords}" fill="none" stroke="{colour}" '
            'stroke-width="2.5"/>'
        )
        for x, y in points:
            parts.append(
                f'<circle cx="{px(x):.1f}" cy="{py(y):.1f}" r="3.5" fill="{colour}"/>'
            )
        legend_y = top + 14 + index * 24
        legend_x = left + plot_w + 16
        parts.append(
            f'<line x1="{legend_x}" y1="{legend_y - 4}" x2="{legend_x + 24}" '
            f'y2="{legend_y - 4}" stroke="{colour}" stroke-width="2.5"/>'
        )
        parts.append(
            f'<text x="{legend_x + 30}" y="{legend_y}" font-family="sans-serif" '
            f'font-size="13" fill="#111827">{escape(name)}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
