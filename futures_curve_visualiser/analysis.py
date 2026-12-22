"""The maths: shape, calendar spreads, roll yield and implied carry.

Definitions I use, stated once so the numbers can be checked:

- A calendar spread is next price minus front price for a pair of
  contracts. Positive means the later contract costs more.
- Contango means every spread is positive. Backwardation means every
  spread is negative. One change of sign gives a hump (up then down) or
  a trough (down then up). Anything else is mixed, which is what seasonal
  commodities like natural gas usually look like.
- Roll yield for a long position rolling from the front contract into the
  next one is (front - next) / next. In contango you sell cheap and buy
  dear, so it is negative. In backwardation it is positive. The annualised
  version compounds that over the months between the two contracts.
- Implied carry is ln(price / spot) divided by years to delivery, using
  whole months. It bundles storage, financing and convenience yield into
  one number. It does not separate them, because prices alone cannot.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from .model import Contract, Curve, month_index, months_between

# A spread smaller than this share of the price counts as flat, so a curve
# that moves by a rounding error is not called contango.
FLAT_TOLERANCE = 0.0005


@dataclass(frozen=True)
class Spread:
    from_month: str
    to_month: str
    months: int
    change: Decimal
    change_pct: float
    annualised_pct: float
    roll_yield_pct: float
    roll_yield_annualised_pct: float


@dataclass(frozen=True)
class CarryPoint:
    month: str
    months_ahead: int
    price: Decimal
    implied_carry_pct: float | None


@dataclass(frozen=True)
class CurveAnalysis:
    curve: Curve
    shape: str
    spreads: tuple[Spread, ...]
    total_change_pct: float
    annualised_slope_pct: float
    front_roll_yield_pct: float
    front_roll_yield_annualised_pct: float
    average_roll_yield_annualised_pct: float
    basis: Decimal | None
    basis_pct: float | None
    steepest: Spread
    flattest: Spread
    carry: tuple[CarryPoint, ...]

    @property
    def name(self) -> str:
        return self.curve.name


def _annualise(ratio: float, months: int) -> float:
    """Compound a growth ratio over a number of months into a yearly rate."""
    if months <= 0:
        raise ValueError("cannot annualise over zero or negative months")
    return (ratio ** (12.0 / months) - 1.0) * 100.0


def spread_between(first: Contract, second: Contract) -> Spread:
    months = months_between(first.month, second.month)
    if months <= 0:
        raise ValueError("spread contracts must be in month order")
    ratio = float(second.price / first.price)
    roll_ratio = float(first.price / second.price)
    return Spread(
        from_month=first.month,
        to_month=second.month,
        months=months,
        change=second.price - first.price,
        change_pct=(ratio - 1.0) * 100.0,
        annualised_pct=_annualise(ratio, months),
        roll_yield_pct=(roll_ratio - 1.0) * 100.0,
        roll_yield_annualised_pct=_annualise(roll_ratio, months),
    )


def classify_shape(curve: Curve) -> str:
    signs: list[int] = []
    for first, second in zip(curve.contracts, curve.contracts[1:]):
        change = float(second.price / first.price - 1)
        if change > FLAT_TOLERANCE:
            signs.append(1)
        elif change < -FLAT_TOLERANCE:
            signs.append(-1)
        else:
            signs.append(0)
    moving = [s for s in signs if s != 0]
    if not moving:
        return "flat"
    if all(s > 0 for s in moving):
        return "contango"
    if all(s < 0 for s in moving):
        return "backwardation"
    changes = sum(1 for a, b in zip(moving, moving[1:]) if a != b)
    if changes == 1 and moving[0] > 0:
        return "hump"
    if changes == 1 and moving[0] < 0:
        return "trough"
    return "mixed"


def analyse_curve(curve: Curve) -> CurveAnalysis:
    spreads = tuple(
        spread_between(first, second)
        for first, second in zip(curve.contracts, curve.contracts[1:])
    )
    total_ratio = float(curve.back.price / curve.front.price)
    # Rolling step by step telescopes: (front/next) x (next/next) x ...
    # collapses to front/back, so the average roll yield over the whole
    # curve is just that ratio annualised over the span. Averaging the
    # annualised step rates instead would badly overstate a seasonal
    # curve, where one steep month compounds to a silly number.
    average_roll = _annualise(1.0 / total_ratio, curve.span_months)
    carry: list[CarryPoint] = []
    for contract in curve.contracts:
        ahead = curve.months_from_as_of(contract.month)
        rate = None
        if curve.spot is not None and ahead > 0:
            rate = math.log(float(contract.price / curve.spot)) / (ahead / 12.0) * 100.0
        carry.append(CarryPoint(contract.month, ahead, contract.price, rate))
    basis = None
    basis_pct = None
    if curve.spot is not None:
        basis = curve.spot - curve.front.price
        basis_pct = float(curve.spot / curve.front.price - 1) * 100.0
    return CurveAnalysis(
        curve=curve,
        shape=classify_shape(curve),
        spreads=spreads,
        total_change_pct=(total_ratio - 1.0) * 100.0,
        annualised_slope_pct=_annualise(total_ratio, curve.span_months),
        front_roll_yield_pct=spreads[0].roll_yield_pct,
        front_roll_yield_annualised_pct=spreads[0].roll_yield_annualised_pct,
        average_roll_yield_annualised_pct=average_roll,
        basis=basis,
        basis_pct=basis_pct,
        steepest=max(spreads, key=lambda s: abs(s.annualised_pct)),
        flattest=min(spreads, key=lambda s: abs(s.annualised_pct)),
        carry=tuple(carry),
    )


def analyse_all(curves: list[Curve]) -> list[CurveAnalysis]:
    return [analyse_curve(curve) for curve in curves]


def rank_by_roll_yield(analyses: list[CurveAnalysis]) -> list[CurveAnalysis]:
    """Best front roll yield for a long position first."""
    return sorted(
        analyses, key=lambda a: a.front_roll_yield_annualised_pct, reverse=True
    )


def normalised_points(curve: Curve) -> list[tuple[int, float]]:
    """Months from the front contract, price with the front set to 100."""
    front = float(curve.front.price)
    return [
        (months_between(curve.front.month, c.month), float(c.price) / front * 100.0)
        for c in curve.contracts
    ]


def interpolate(curve: Curve, month: str, method: str = "linear") -> float:
    """Estimate a price for a month between two listed contracts.

    Linear joins the two prices with a straight line. Log-linear joins
    them at a constant percentage rate, which suits a curve that grows by
    carry. Neither extrapolates: outside the listed range is an error,
    because a made up price beyond the data helps nobody.
    """
    if method not in ("linear", "log"):
        raise ValueError(f"unknown interpolation method {method!r}")
    exact = curve.contract(month)
    if exact is not None:
        return float(exact.price)
    target = month_index(month)
    if target < month_index(curve.front.month) or target > month_index(curve.back.month):
        raise ValueError(
            f"{month} is outside the listed range "
            f"{curve.front.month} to {curve.back.month}, I will not extrapolate"
        )
    for first, second in zip(curve.contracts, curve.contracts[1:]):
        low, high = month_index(first.month), month_index(second.month)
        if low < target < high:
            share = (target - low) / (high - low)
            if method == "linear":
                return float(first.price) + share * float(second.price - first.price)
            return float(first.price) * float(second.price / first.price) ** share
    raise ValueError(f"could not interpolate {month}")  # pragma: no cover


def apply_scenario(
    curve: Curve,
    parallel_pct: float = 0.0,
    steepen_pct_per_year: float = 0.0,
) -> Curve:
    """Shift a curve and return the new one, leaving the original alone.

    A parallel shift moves every price, spot included, by the same
    percent. Steepening rotates the curve around the front contract:
    each later contract moves by the given percent per year from the
    front. Positive steepening pushes a curve towards contango, negative
    towards backwardation. It is a what-if tool, not a forecast.
    """
    if parallel_pct <= -100:
        raise ValueError("a parallel shift of -100% or more wipes out the price")
    contracts = []
    for contract in curve.contracts:
        years = months_between(curve.front.month, contract.month) / 12.0
        factor = (1.0 + parallel_pct / 100.0) * (
            1.0 + steepen_pct_per_year / 100.0 * years
        )
        if factor <= 0:
            raise ValueError("that scenario pushes a price to zero or below")
        price = (contract.price * Decimal(str(factor))).quantize(Decimal("0.0001"))
        contracts.append(Contract(contract.month, price))
    spot = None
    if curve.spot is not None:
        spot = (curve.spot * Decimal(str(1.0 + parallel_pct / 100.0))).quantize(
            Decimal("0.0001")
        )
    return Curve(
        name=curve.name,
        unit=curve.unit,
        currency=curve.currency,
        as_of=curve.as_of,
        contracts=tuple(contracts),
        spot=spot,
    )
