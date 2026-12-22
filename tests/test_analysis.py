import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from futures_curve_visualiser.analysis import (
    analyse_curve,
    apply_scenario,
    classify_shape,
    interpolate,
    normalised_points,
    rank_by_roll_yield,
    spread_between,
)
from futures_curve_visualiser.load import load_curves
from futures_curve_visualiser.model import (
    Contract,
    Curve,
    add_months,
    months_between,
    parse_month,
    validate_curve,
)

ROOT = Path(__file__).resolve().parent.parent


def make_curve(prices, months=None, spot=None, name="Test"):
    if months is None:
        months = [add_months("2027-01", i) for i in range(len(prices))]
    return Curve(
        name=name,
        unit="unit",
        currency="USD",
        as_of=date(2026, 12, 22),
        contracts=tuple(
            Contract(month, Decimal(str(price)))
            for month, price in zip(months, prices)
        ),
        spot=Decimal(str(spot)) if spot is not None else None,
    )


class MonthTests(unittest.TestCase):
    def test_parse_month(self):
        self.assertEqual(parse_month("2027-01"), (2027, 1))

    def test_parse_month_rejects_bad_forms(self):
        for bad in ["2027-1", "Jan 2027", "2027/01", "2027-13", "2027-00", ""]:
            with self.assertRaises(ValueError):
                parse_month(bad)

    def test_months_between_across_years(self):
        self.assertEqual(months_between("2027-01", "2028-12"), 23)
        self.assertEqual(months_between("2028-12", "2027-01"), -23)

    def test_add_months(self):
        self.assertEqual(add_months("2027-11", 3), "2028-02")
        self.assertEqual(add_months("2027-01", -1), "2026-12")


class ModelTests(unittest.TestCase):
    def test_contract_price_must_be_positive(self):
        with self.assertRaises(ValueError):
            Contract("2027-01", Decimal("0"))
        with self.assertRaises(ValueError):
            Contract("2027-01", Decimal("-5"))

    def test_curve_needs_two_contracts(self):
        with self.assertRaises(ValueError):
            make_curve([100])

    def test_curve_rejects_duplicate_months(self):
        with self.assertRaises(ValueError):
            make_curve([100, 101], months=["2027-01", "2027-01"])

    def test_curve_rejects_out_of_order_months(self):
        with self.assertRaises(ValueError):
            make_curve([100, 101], months=["2027-03", "2027-01"])

    def test_curve_rejects_bad_spot(self):
        with self.assertRaises(ValueError):
            make_curve([100, 101], spot=0)

    def test_front_back_and_span(self):
        curve = make_curve([100, 110], months=["2027-01", "2028-01"])
        self.assertEqual(curve.front.price, Decimal("100"))
        self.assertEqual(curve.back.price, Decimal("110"))
        self.assertEqual(curve.span_months, 12)

    def test_months_from_as_of(self):
        curve = make_curve([100, 101], months=["2027-01", "2027-07"])
        self.assertEqual(curve.months_from_as_of("2027-01"), 1)
        self.assertEqual(curve.months_from_as_of("2027-07"), 7)


class ShapeTests(unittest.TestCase):
    def test_contango(self):
        self.assertEqual(classify_shape(make_curve([100, 101, 103])), "contango")

    def test_backwardation(self):
        self.assertEqual(
            classify_shape(make_curve([103, 101, 100])), "backwardation"
        )

    def test_flat(self):
        self.assertEqual(classify_shape(make_curve([100, 100.01, 99.99])), "flat")

    def test_hump(self):
        self.assertEqual(classify_shape(make_curve([100, 105, 108, 102])), "hump")

    def test_trough(self):
        self.assertEqual(classify_shape(make_curve([108, 100, 95, 104])), "trough")

    def test_mixed(self):
        self.assertEqual(
            classify_shape(make_curve([100, 105, 98, 104, 97])), "mixed"
        )

    def test_small_wiggle_does_not_break_contango(self):
        # A dip inside the flat tolerance is noise, not a shape change.
        self.assertEqual(
            classify_shape(make_curve([100, 102, 101.99, 105])), "contango"
        )


class SpreadTests(unittest.TestCase):
    def test_spread_change_and_percent(self):
        spread = spread_between(
            Contract("2027-01", Decimal("100")), Contract("2027-04", Decimal("103"))
        )
        self.assertEqual(spread.months, 3)
        self.assertEqual(spread.change, Decimal("3"))
        self.assertAlmostEqual(spread.change_pct, 3.0)

    def test_annualised_compounds(self):
        spread = spread_between(
            Contract("2027-01", Decimal("100")), Contract("2027-07", Decimal("110"))
        )
        self.assertAlmostEqual(spread.annualised_pct, 21.0, places=6)

    def test_roll_yield_negative_in_contango(self):
        spread = spread_between(
            Contract("2027-01", Decimal("100")), Contract("2027-02", Decimal("101"))
        )
        self.assertLess(spread.roll_yield_pct, 0)
        self.assertAlmostEqual(spread.roll_yield_pct, (100 / 101 - 1) * 100)

    def test_roll_yield_positive_in_backwardation(self):
        spread = spread_between(
            Contract("2027-01", Decimal("101")), Contract("2027-02", Decimal("100"))
        )
        self.assertGreater(spread.roll_yield_pct, 0)

    def test_spread_rejects_reverse_order(self):
        with self.assertRaises(ValueError):
            spread_between(
                Contract("2027-02", Decimal("100")),
                Contract("2027-01", Decimal("101")),
            )


class AnalysisTests(unittest.TestCase):
    def test_total_change_and_slope(self):
        analysis = analyse_curve(
            make_curve([100, 110], months=["2027-01", "2028-01"])
        )
        self.assertAlmostEqual(analysis.total_change_pct, 10.0)
        self.assertAlmostEqual(analysis.annualised_slope_pct, 10.0)

    def test_average_roll_yield_telescopes(self):
        # Steps down then up: sequential rolls collapse to front over back.
        curve = make_curve(
            [100, 90, 95, 110],
            months=["2027-01", "2027-04", "2027-07", "2028-01"],
        )
        analysis = analyse_curve(curve)
        expected = ((100 / 110) ** (12 / 12) - 1) * 100
        self.assertAlmostEqual(
            analysis.average_roll_yield_annualised_pct, expected, places=6
        )
        self.assertLess(analysis.average_roll_yield_annualised_pct, 0)
        # Even though the front roll on its own is strongly positive.
        self.assertGreater(analysis.front_roll_yield_annualised_pct, 0)

    def test_basis(self):
        analysis = analyse_curve(make_curve([100, 101], spot=102))
        self.assertEqual(analysis.basis, Decimal("2"))
        self.assertAlmostEqual(analysis.basis_pct, 2.0)

    def test_no_spot_means_no_basis_or_carry(self):
        analysis = analyse_curve(make_curve([100, 101]))
        self.assertIsNone(analysis.basis)
        self.assertTrue(all(p.implied_carry_pct is None for p in analysis.carry))

    def test_implied_carry(self):
        import math

        curve = make_curve([101, 102], months=["2027-01", "2027-02"], spot=100)
        analysis = analyse_curve(curve)
        # One month ahead, ln(101/100) over 1/12 of a year.
        self.assertAlmostEqual(
            analysis.carry[0].implied_carry_pct,
            math.log(1.01) * 12 * 100,
            places=6,
        )

    def test_steepest_and_flattest(self):
        curve = make_curve(
            [100, 101, 110], months=["2027-01", "2027-07", "2027-08"]
        )
        analysis = analyse_curve(curve)
        self.assertEqual(analysis.steepest.from_month, "2027-07")
        self.assertEqual(analysis.flattest.from_month, "2027-01")

    def test_rank_by_roll_yield(self):
        backward = analyse_curve(make_curve([110, 100], name="Backward"))
        contango = analyse_curve(make_curve([100, 110], name="Contango"))
        ranked = rank_by_roll_yield([contango, backward])
        self.assertEqual([a.name for a in ranked], ["Backward", "Contango"])

    def test_normalised_points_start_at_100(self):
        points = normalised_points(make_curve([50, 55, 45]))
        self.assertEqual(points[0], (0, 100.0))
        self.assertAlmostEqual(points[1][1], 110.0)
        self.assertAlmostEqual(points[2][1], 90.0)


class InterpolateTests(unittest.TestCase):
    def setUp(self):
        self.curve = make_curve(
            [100, 112], months=["2027-01", "2027-07"], spot=99
        )

    def test_exact_month_returns_listed_price(self):
        self.assertEqual(interpolate(self.curve, "2027-01"), 100.0)

    def test_linear_midpoint(self):
        self.assertAlmostEqual(interpolate(self.curve, "2027-04"), 106.0)

    def test_log_midpoint_is_geometric(self):
        self.assertAlmostEqual(
            interpolate(self.curve, "2027-04", "log"), (100 * 112) ** 0.5
        )

    def test_no_extrapolation(self):
        with self.assertRaises(ValueError):
            interpolate(self.curve, "2026-12")
        with self.assertRaises(ValueError):
            interpolate(self.curve, "2027-08")

    def test_unknown_method(self):
        with self.assertRaises(ValueError):
            interpolate(self.curve, "2027-04", "cubic")


class ScenarioTests(unittest.TestCase):
    def test_parallel_shift_moves_everything_including_spot(self):
        curve = make_curve([100, 110], months=["2027-01", "2028-01"], spot=99)
        shifted = apply_scenario(curve, parallel_pct=10)
        self.assertEqual(shifted.front.price, Decimal("110.0000"))
        self.assertEqual(shifted.back.price, Decimal("121.0000"))
        self.assertEqual(shifted.spot, Decimal("108.9000"))
        # The original is untouched.
        self.assertEqual(curve.front.price, Decimal("100"))

    def test_parallel_shift_keeps_shape_and_roll_yield(self):
        curve = make_curve([100, 110], months=["2027-01", "2028-01"])
        before = analyse_curve(curve)
        after = analyse_curve(apply_scenario(curve, parallel_pct=25))
        self.assertEqual(before.shape, after.shape)
        self.assertAlmostEqual(
            before.front_roll_yield_annualised_pct,
            after.front_roll_yield_annualised_pct,
            places=4,
        )

    def test_steepening_can_flip_backwardation_to_contango(self):
        curve = make_curve([100, 96], months=["2027-01", "2028-01"])
        shifted = apply_scenario(curve, steepen_pct_per_year=10)
        self.assertEqual(classify_shape(curve), "backwardation")
        self.assertEqual(classify_shape(shifted), "contango")
        # The front contract is the pivot, so it does not move.
        self.assertEqual(shifted.front.price, Decimal("100.0000"))

    def test_scenario_rejects_price_wipeout(self):
        curve = make_curve([100, 110])
        with self.assertRaises(ValueError):
            apply_scenario(curve, parallel_pct=-100)
        with self.assertRaises(ValueError):
            apply_scenario(curve, steepen_pct_per_year=-2000)


class ValidateTests(unittest.TestCase):
    def test_clean_curve_has_no_issues(self):
        curve = make_curve([100, 101, 102], spot=99.5)
        self.assertEqual(validate_curve(curve), [])

    def test_missing_spot_warns(self):
        issues = validate_curve(make_curve([100, 101]))
        self.assertEqual(len(issues), 1)
        self.assertIn("no spot", issues[0].message)

    def test_big_jump_warns(self):
        curve = make_curve([100, 140], spot=100)
        messages = [i.message for i in validate_curve(curve)]
        self.assertTrue(any("jumps" in m for m in messages))

    def test_front_in_the_past_warns(self):
        curve = make_curve([100, 101], months=["2026-01", "2026-03"], spot=100)
        messages = [i.message for i in validate_curve(curve)]
        self.assertTrue(any("before the as-of" in m for m in messages))

    def test_long_gap_warns(self):
        curve = make_curve([100, 101], months=["2027-01", "2028-06"], spot=100)
        messages = [i.message for i in validate_curve(curve)]
        self.assertTrue(any("gap" in m for m in messages))


class SampleDataTests(unittest.TestCase):
    def setUp(self):
        self.curves = load_curves(ROOT / "data" / "sample_curves.json")
        self.by_name = {c.name: c for c in self.curves}

    def test_six_sample_curves(self):
        self.assertEqual(len(self.curves), 6)

    def test_sample_shapes_cover_the_set(self):
        shapes = {c.name: classify_shape(c) for c in self.curves}
        self.assertEqual(shapes["Brent crude"], "backwardation")
        self.assertEqual(shapes["Gold"], "contango")
        self.assertEqual(shapes["Aluminium"], "contango")
        self.assertEqual(shapes["Copper"], "hump")
        self.assertEqual(shapes["Natural gas"], "trough")
        self.assertEqual(shapes["Wheat"], "mixed")

    def test_brent_numbers(self):
        analysis = analyse_curve(self.by_name["Brent crude"])
        self.assertAlmostEqual(analysis.total_change_pct, -8.77, places=2)
        self.assertAlmostEqual(analysis.annualised_slope_pct, -4.68, places=2)
        self.assertAlmostEqual(
            analysis.front_roll_yield_annualised_pct, 8.40, places=2
        )

    def test_natural_gas_front_roll_flatters_it(self):
        # The front roll looks great because the winter premium collapses
        # into spring. Over the whole curve rolling still costs money.
        analysis = analyse_curve(self.by_name["Natural gas"])
        self.assertGreater(analysis.front_roll_yield_annualised_pct, 20)
        self.assertLess(analysis.average_roll_yield_annualised_pct, 0)

    def test_gold_carry_is_steady(self):
        analysis = analyse_curve(self.by_name["Gold"])
        carries = [p.implied_carry_pct for p in analysis.carry]
        self.assertTrue(all(2.5 < c < 3.8 for c in carries))


if __name__ == "__main__":
    unittest.main()
