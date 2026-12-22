"""Read curves from JSON or CSV.

JSON shape:

    {
      "as_of": "2026-12-22",
      "curves": [
        {"name": "Brent crude", "unit": "barrel", "currency": "USD",
         "spot": 82.40,
         "contracts": [{"month": "2027-01", "price": 82.10}, ...]}
      ]
    }

CSV shape, one row per contract:

    commodity,unit,currency,as_of,spot,month,price
    Brent crude,barrel,USD,2026-12-22,82.40,2027-01,82.10

In the CSV the spot column may be left blank. If it is filled in it must
agree on every row for the same commodity, because two spot prices for
one curve means somebody pasted the wrong column.
"""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .model import Contract, Curve


def _decimal(value: object, what: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{what} is not a number: {value!r}") from None


def _date(value: object, what: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValueError(f"{what} is not a YYYY-MM-DD date: {value!r}") from None


def load_json(path: Path) -> list[Curve]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} is not valid JSON: {exc}") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("curves"), list):
        raise ValueError(f"{path.name}: expected an object with a curves list")
    curves: list[Curve] = []
    for entry in raw["curves"]:
        if not isinstance(entry, dict):
            raise ValueError(f"{path.name}: each curve must be an object")
        name = str(entry.get("name", "")).strip()
        as_of = _date(entry.get("as_of", raw.get("as_of")), f"{name} as_of")
        contracts = []
        for item in entry.get("contracts", []):
            contracts.append(
                Contract(
                    month=str(item.get("month", "")),
                    price=_decimal(item.get("price"), f"{name} price"),
                )
            )
        spot = entry.get("spot")
        curves.append(
            Curve(
                name=name,
                unit=str(entry.get("unit", "")).strip(),
                currency=str(entry.get("currency", "")).strip(),
                as_of=as_of,
                contracts=tuple(contracts),
                spot=_decimal(spot, f"{name} spot") if spot is not None else None,
            )
        )
    if not curves:
        raise ValueError(f"{path.name}: no curves found")
    _check_unique_names(curves)
    return curves


def load_csv(path: Path) -> list[Curve]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError(f"{path.name}: no data rows")
    required = {"commodity", "month", "price"}
    missing = required - set(rows[0].keys())
    if missing:
        raise ValueError(
            f"{path.name}: missing columns {', '.join(sorted(missing))}"
        )
    grouped: dict[str, dict] = {}
    for number, row in enumerate(rows, start=2):
        name = (row.get("commodity") or "").strip()
        if not name:
            raise ValueError(f"{path.name} line {number}: blank commodity")
        entry = grouped.setdefault(
            name,
            {
                "unit": (row.get("unit") or "").strip(),
                "currency": (row.get("currency") or "").strip(),
                "as_of": None,
                "spot": None,
                "contracts": [],
            },
        )
        as_of_text = (row.get("as_of") or "").strip()
        if as_of_text:
            as_of = _date(as_of_text, f"{name} as_of")
            if entry["as_of"] is not None and entry["as_of"] != as_of:
                raise ValueError(f"{name}: rows disagree on the as-of date")
            entry["as_of"] = as_of
        spot_text = (row.get("spot") or "").strip()
        if spot_text:
            spot = _decimal(spot_text, f"{name} spot")
            if entry["spot"] is not None and entry["spot"] != spot:
                raise ValueError(f"{name}: rows disagree on the spot price")
            entry["spot"] = spot
        entry["contracts"].append(
            Contract(
                month=(row.get("month") or "").strip(),
                price=_decimal((row.get("price") or "").strip(), f"{name} price"),
            )
        )
    curves = []
    for name, entry in grouped.items():
        if entry["as_of"] is None:
            raise ValueError(f"{name}: no as-of date in the CSV")
        contracts = tuple(sorted(entry["contracts"], key=lambda c: c.month))
        curves.append(
            Curve(
                name=name,
                unit=entry["unit"],
                currency=entry["currency"],
                as_of=entry["as_of"],
                contracts=contracts,
                spot=entry["spot"],
            )
        )
    _check_unique_names(curves)
    return curves


def _check_unique_names(curves: list[Curve]) -> None:
    seen: set[str] = set()
    for curve in curves:
        key = curve.name.lower()
        if key in seen:
            raise ValueError(f"duplicate curve name {curve.name!r}")
        seen.add(key)


def load_curves(path: Path) -> list[Curve]:
    if not path.exists():
        raise ValueError(f"file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".json":
        return load_json(path)
    if suffix == ".csv":
        return load_csv(path)
    raise ValueError(f"{path.name}: use a .json or .csv file")


def find_curve(curves: list[Curve], name: str) -> Curve:
    """Find a curve by exact name, then by a unique partial match."""
    lowered = name.strip().lower()
    for curve in curves:
        if curve.name.lower() == lowered:
            return curve
    matches = [c for c in curves if lowered in c.name.lower()]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        known = ", ".join(c.name for c in curves)
        raise ValueError(f"no curve matches {name!r}. Known curves: {known}")
    known = ", ".join(c.name for c in matches)
    raise ValueError(f"{name!r} matches more than one curve: {known}")
