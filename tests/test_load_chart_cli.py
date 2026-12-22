import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from futures_curve_visualiser.analysis import analyse_all
from futures_curve_visualiser.chart import ascii_chart, svg_chart
from futures_curve_visualiser.cli import main
from futures_curve_visualiser.load import find_curve, load_curves
from futures_curve_visualiser.report import render

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_JSON = ROOT / "data" / "sample_curves.json"
SAMPLE_CSV = ROOT / "data" / "sample_curves.csv"


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class LoadTests(unittest.TestCase):
    def test_json_and_csv_agree(self):
        from_json = load_curves(SAMPLE_JSON)
        from_csv = load_curves(SAMPLE_CSV)
        self.assertEqual(
            [(c.name, c.spot, c.contracts) for c in from_json],
            [(c.name, c.spot, c.contracts) for c in from_csv],
        )

    def test_missing_file(self):
        with self.assertRaises(ValueError):
            load_curves(ROOT / "data" / "nope.json")

    def test_unknown_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curves.txt"
            path.write_text("hello")
            with self.assertRaises(ValueError):
                load_curves(path)

    def test_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curves.json"
            path.write_text("{not json")
            with self.assertRaises(ValueError):
                load_curves(path)

    def test_csv_missing_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curves.csv"
            path.write_text("commodity,month\nBrent,2027-01\n")
            with self.assertRaises(ValueError):
                load_curves(path)

    def test_csv_rows_must_agree_on_spot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curves.csv"
            path.write_text(
                "commodity,unit,currency,as_of,spot,month,price\n"
                "Brent,barrel,USD,2026-12-22,82.40,2027-01,82.10\n"
                "Brent,barrel,USD,2026-12-22,90.00,2027-02,81.55\n"
            )
            with self.assertRaises(ValueError):
                load_curves(path)

    def test_csv_contracts_get_sorted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curves.csv"
            path.write_text(
                "commodity,unit,currency,as_of,spot,month,price\n"
                "Brent,barrel,USD,2026-12-22,,2027-02,81.55\n"
                "Brent,barrel,USD,2026-12-22,,2027-01,82.10\n"
            )
            curves = load_curves(path)
            self.assertEqual(curves[0].front.month, "2027-01")
            self.assertIsNone(curves[0].spot)

    def test_duplicate_curve_names_rejected(self):
        payload = {
            "as_of": "2026-12-22",
            "curves": [
                {
                    "name": "Brent",
                    "contracts": [
                        {"month": "2027-01", "price": 80},
                        {"month": "2027-02", "price": 81},
                    ],
                },
                {
                    "name": "brent",
                    "contracts": [
                        {"month": "2027-01", "price": 80},
                        {"month": "2027-02", "price": 81},
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curves.json"
            path.write_text(json.dumps(payload))
            with self.assertRaises(ValueError):
                load_curves(path)


class FindTests(unittest.TestCase):
    def setUp(self):
        self.curves = load_curves(SAMPLE_JSON)

    def test_exact_and_partial_match(self):
        self.assertEqual(find_curve(self.curves, "Brent crude").name, "Brent crude")
        self.assertEqual(find_curve(self.curves, "brent").name, "Brent crude")
        self.assertEqual(find_curve(self.curves, "gas").name, "Natural gas")

    def test_unknown_name_lists_known_curves(self):
        with self.assertRaises(ValueError) as caught:
            find_curve(self.curves, "platinum")
        self.assertIn("Brent crude", str(caught.exception))


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.curves = load_curves(SAMPLE_JSON)

    def test_ascii_chart_has_legend_and_axis(self):
        chart = ascii_chart(self.curves)
        self.assertIn("front contract set to 100", chart)
        for curve in self.curves:
            self.assertIn(curve.name, chart)
        self.assertIn("23 months", chart)

    def test_ascii_chart_rejects_tiny_size(self):
        with self.assertRaises(ValueError):
            ascii_chart(self.curves, width=10)

    def test_svg_chart_structure(self):
        svg = svg_chart(self.curves)
        self.assertTrue(svg.startswith("<svg"))
        self.assertEqual(svg.count("<polyline"), 6)
        self.assertIn("front contract = 100", svg)
        for curve in self.curves:
            self.assertIn(curve.name, svg)

    def test_svg_actual_prices(self):
        svg = svg_chart([self.curves[0]], normalised=False, title="Brent")
        self.assertIn("<title>Brent</title>", svg)
        self.assertNotIn("front contract = 100", svg)

    def test_svg_escapes_names(self):
        from dataclasses import replace

        curve = replace(self.curves[0], name="A <b> & B")
        svg = svg_chart([curve])
        self.assertIn("A &lt;b&gt; &amp; B", svg)
        self.assertNotIn("A <b>", svg)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.analyses = analyse_all(load_curves(SAMPLE_JSON))

    def test_text_report(self):
        text = render([self.analyses[0]], "text")
        self.assertIn("backwardation", text)
        self.assertIn("Calendar spreads", text)
        self.assertIn("Annualising a", text)

    def test_markdown_report_has_tables(self):
        text = render([self.analyses[0]], "markdown")
        self.assertIn("## Brent crude", text)
        self.assertIn("| From | To |", text)

    def test_comparison_markdown_ranks_natural_gas_first(self):
        text = render(self.analyses, "markdown", comparison=True)
        rows = [line for line in text.splitlines() if line.startswith("| ")]
        self.assertIn("Natural gas", rows[1])

    def test_csv_report(self):
        text = render(self.analyses, "csv")
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("commodity,from_month"))
        # One row per spread: 8 + 6 + 5 + 5 + 7 + 5.
        self.assertEqual(len(lines), 1 + 36)

    def test_json_report_round_trips(self):
        payload = json.loads(render(self.analyses, "json"))
        self.assertEqual(len(payload), 6)
        brent = payload[0]
        self.assertEqual(brent["shape"], "backwardation")
        self.assertEqual(brent["front"]["price"], 82.1)

    def test_unknown_format(self):
        with self.assertRaises(ValueError):
            render(self.analyses, "yaml")


class CliTests(unittest.TestCase):
    def test_list(self):
        code, out, _ = run_cli(["list"])
        self.assertEqual(code, 0)
        self.assertIn("Brent crude", out)
        self.assertIn("Wheat", out)

    def test_analyse_one_and_all(self):
        code, out, _ = run_cli(["analyse", "gold"])
        self.assertEqual(code, 0)
        self.assertIn("contango", out)
        code, out, _ = run_cli(["analyse"])
        self.assertEqual(code, 0)
        self.assertIn("Natural gas", out)

    def test_compare_formats(self):
        for fmt in ["text", "markdown", "csv", "json"]:
            code, out, _ = run_cli(["compare", "--format", fmt])
            self.assertEqual(code, 0, fmt)
            self.assertTrue(out.strip(), fmt)

    def test_chart_ascii_and_svg(self):
        code, out, _ = run_cli(["chart"])
        self.assertEqual(code, 0)
        self.assertIn("Brent crude", out)
        code, out, _ = run_cli(["chart", "brent", "--format", "svg", "--actual"])
        self.assertEqual(code, 0)
        self.assertIn("<svg", out)

    def test_chart_actual_rejects_many_curves(self):
        code, _, err = run_cli(["chart", "--format", "svg", "--actual"])
        self.assertEqual(code, 2)
        self.assertIn("one curve", err)

    def test_chart_writes_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "curves.svg"
            code, out, _ = run_cli(
                ["chart", "--format", "svg", "--output", str(target)]
            )
            self.assertEqual(code, 0)
            self.assertTrue(target.read_text().startswith("<svg"))

    def test_interpolate(self):
        code, out, _ = run_cli(["interpolate", "brent", "2027-05"])
        self.assertEqual(code, 0)
        self.assertIn("80.2000", out)

    def test_interpolate_outside_range_is_bad_input(self):
        code, _, err = run_cli(["interpolate", "brent", "2030-01"])
        self.assertEqual(code, 2)
        self.assertIn("extrapolate", err)

    def test_scenario(self):
        code, out, _ = run_cli(
            ["scenario", "brent", "--steepen-pct-per-year", "10"]
        )
        self.assertEqual(code, 0)
        self.assertIn("backwardation to contango", out)

    def test_validate_clean_sample(self):
        code, out, _ = run_cli(["validate"])
        self.assertEqual(code, 0)
        self.assertIn("No problems", out)

    def test_validate_finds_problems_with_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curves.csv"
            path.write_text(
                "commodity,unit,currency,as_of,spot,month,price\n"
                "Brent,barrel,USD,2026-12-22,,2027-01,80\n"
                "Brent,barrel,USD,2026-12-22,,2027-02,120\n"
            )
            code, out, _ = run_cli(["--file", str(path), "validate"])
            self.assertEqual(code, 1)
            self.assertIn("warning", out)

    def test_unknown_commodity_is_bad_input(self):
        code, _, err = run_cli(["analyse", "platinum"])
        self.assertEqual(code, 2)
        self.assertIn("Known curves", err)

    def test_csv_file_option(self):
        code, out, _ = run_cli(["--file", str(SAMPLE_CSV), "compare"])
        self.assertEqual(code, 0)
        self.assertIn("Natural gas", out)


if __name__ == "__main__":
    unittest.main()
