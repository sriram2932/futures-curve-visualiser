"""Data model for a futures curve.

A curve is one commodity at one moment: a spot price (optional) and a list
of contracts, each with a delivery month and a price. Prices are Decimal so
the numbers I type in come back out exactly. The maths that needs logs or
roots converts to float in analysis.py, and says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def parse_month(text: str) -> tuple[int, int]:
    """Parse a YYYY-MM delivery month. Raises ValueError on anything else."""
    match = MONTH_RE.match(text.strip())
    if not match:
        raise ValueError(f"month {text!r} is not in YYYY-MM form")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ValueError(f"month {text!r} has a month outside 1 to 12")
    if year < 1900 or year > 2200:
        raise ValueError(f"month {text!r} has an implausible year")
    return year, month


def month_index(text: str) -> int:
    """Turn YYYY-MM into a single number so months can be subtracted."""
    year, month = parse_month(text)
    return year * 12 + (month - 1)


def months_between(start: str, end: str) -> int:
    """Whole months from start to end. Negative if end is earlier."""
    return month_index(end) - month_index(start)


def add_months(text: str, count: int) -> str:
    index = month_index(text) + count
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


@dataclass(frozen=True)
class Contract:
    month: str
    price: Decimal

    def __post_init__(self) -> None:
        parse_month(self.month)
        if self.price <= 0:
            raise ValueError(f"price for {self.month} must be above zero")


@dataclass(frozen=True)
class Curve:
    name: str
    unit: str
    currency: str
    as_of: date
    contracts: tuple[Contract, ...]
    spot: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("a curve needs a name")
        if len(self.contracts) < 2:
            raise ValueError(f"{self.name}: a curve needs at least two contracts")
        months = [c.month for c in self.contracts]
        if len(set(months)) != len(months):
            raise ValueError(f"{self.name}: duplicate delivery months")
        if months != sorted(months, key=month_index):
            raise ValueError(f"{self.name}: contracts must be in month order")
        if self.spot is not None and self.spot <= 0:
            raise ValueError(f"{self.name}: spot price must be above zero")

    @property
    def front(self) -> Contract:
        return self.contracts[0]

    @property
    def back(self) -> Contract:
        return self.contracts[-1]

    @property
    def span_months(self) -> int:
        return months_between(self.front.month, self.back.month)

    def months_from_as_of(self, month: str) -> int:
        """Whole months from the as-of month to a delivery month.

        This is an approximation. Real contracts have exact expiry and
        delivery dates. Whole months are honest enough for comparing the
        shape of a curve, and the README says so.
        """
        return month_index(month) - (self.as_of.year * 12 + self.as_of.month - 1)

    def contract(self, month: str) -> Contract | None:
        for item in self.contracts:
            if item.month == month:
                return item
        return None


@dataclass(frozen=True)
class Issue:
    severity: str  # "error" or "warning"
    curve: str
    message: str


def validate_curve(curve: Curve, jump_warn_pct: float = 25.0) -> list[Issue]:
    """Soft checks that loading alone does not catch.

    Loading already refuses duplicate months, out-of-order contracts and
    prices at or below zero. These checks look for things that are legal
    but smell wrong: a front contract already in the past, a very large
    jump between neighbours, or a spot price far from the front contract.
    """
    issues: list[Issue] = []
    if curve.months_from_as_of(curve.front.month) < 0:
        issues.append(
            Issue(
                "warning",
                curve.name,
                f"front contract {curve.front.month} is before the as-of "
                f"month {curve.as_of:%Y-%m}",
            )
        )
    for first, second in zip(curve.contracts, curve.contracts[1:]):
        change = float(second.price / first.price - 1) * 100
        if abs(change) > jump_warn_pct:
            issues.append(
                Issue(
                    "warning",
                    curve.name,
                    f"price jumps {change:+.1f}% from {first.month} to "
                    f"{second.month}, check for a typo or a unit change",
                )
            )
        gap = months_between(first.month, second.month)
        if gap > 12:
            issues.append(
                Issue(
                    "warning",
                    curve.name,
                    f"gap of {gap} months between {first.month} and "
                    f"{second.month}, spreads across it are hard to compare",
                )
            )
    if curve.spot is not None:
        basis_pct = float(curve.spot / curve.front.price - 1) * 100
        if abs(basis_pct) > jump_warn_pct:
            issues.append(
                Issue(
                    "warning",
                    curve.name,
                    f"spot is {basis_pct:+.1f}% away from the front contract, "
                    "check the units match",
                )
            )
    else:
        issues.append(
            Issue("warning", curve.name, "no spot price, implied carry is skipped")
        )
    return issues
