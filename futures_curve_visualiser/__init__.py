"""Futures curve visualiser.

Shape, calendar spreads, roll yield and implied carry for sample
commodity futures curves, with ASCII and SVG charts. Standard library
only, sample data only, no live prices and no financial advice.
"""

from .analysis import analyse_all, analyse_curve, apply_scenario, interpolate
from .load import find_curve, load_curves
from .model import Contract, Curve

__all__ = [
    "Contract",
    "Curve",
    "analyse_all",
    "analyse_curve",
    "apply_scenario",
    "find_curve",
    "interpolate",
    "load_curves",
]

__version__ = "1.0.0"
