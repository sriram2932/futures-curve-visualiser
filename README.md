# Futures Curve Visualiser

A futures curve is just a list of prices for delivery in different months. The shape of that list tells you a lot. If later months cost more, the market is in contango and holding a long position costs you money every time you roll it forward. If later months cost less, it is in backwardation and rolling pays you instead.

I built this to see those shapes side by side and put numbers on them: calendar spreads, roll yield, and the implied cost of carry hiding in each price. It draws the curves too, in the terminal and as an SVG file.

The prices are made up. All six sample curves are numbers I typed in to show the different shapes, dated 22 Dec 2026. There is no live data feed, no broker connection, and nothing here is financial advice. It is a learning tool.

## What it does

- Loads curves from JSON or CSV. The same sample data ships in both forms, and a test checks they agree.
- Classifies each curve as contango, backwardation, flat, a hump, a trough, or mixed.
- Works out every calendar spread between neighbouring contracts: the change, the percent change, the annualised rate, and the roll yield for a long position rolling across that step.
- Reports the front roll yield and the average roll yield across the whole curve. Those two can disagree, and the disagreement is often the interesting part.
- Estimates implied carry against the spot price, and the basis between spot and the front contract.
- Ranks curves by front roll yield, best first.
- Draws all curves on one set of axes with each front contract set to 100, as ASCII art or as a standalone SVG. One curve on its own can be drawn at real prices.
- Interpolates a price for a month with no listed contract, linearly or log-linearly. It refuses to extrapolate past the ends of the curve.
- Runs what-if scenarios: shift a whole curve up or down, or steepen and flatten it around the front contract, then re-analyse it.
- Validates the data for smells: big jumps between neighbours, long gaps, a front contract in the past, spot far from the front.

Standard library only. No dependencies to install.

## Run it

```bash
python3 scripts/demo.py
python3 -m futures_curve_visualiser list
python3 -m futures_curve_visualiser compare
python3 -m futures_curve_visualiser analyse brent
python3 -m futures_curve_visualiser analyse gold --format markdown
python3 -m futures_curve_visualiser chart
python3 -m futures_curve_visualiser chart --format svg --output examples/curves.svg
python3 -m futures_curve_visualiser chart brent --format svg --actual
python3 -m futures_curve_visualiser interpolate brent 2027-05
python3 -m futures_curve_visualiser scenario brent --steepen-pct-per-year 10
python3 -m futures_curve_visualiser validate
python3 -m futures_curve_visualiser --file data/sample_curves.csv compare
```

Commodity names can be partial. `brent`, `gold` and `gas` all work.

Exit code 0 means fine, 1 means validate found problems, 2 means bad input. A curve in steep contango is a finding, not an error, so analyse still exits 0.

Run the tests with `python3 -m unittest discover -s tests`, or `pip install -r requirements-dev.txt` and then `python3 -m pytest`. There are 84 tests.

## The sample curves, as they came out

| Commodity | Shape | Slope a year | Front roll yield a year | Average roll yield a year |
|---|---|---:|---:|---:|
| Natural gas | trough | +7.46% | +28.84% | -6.94% |
| Brent crude | backwardation | -4.68% | +8.40% | +4.91% |
| Gold | contango | +3.69% | -3.53% | -3.56% |
| Aluminium | contango | +5.46% | -5.81% | -5.17% |
| Wheat | mixed | +1.60% | -6.46% | -1.57% |
| Copper | hump | -0.53% | -8.03% | +0.54% |

A few things worth noticing:

- Natural gas tops the ranking, and it should not fool anyone. Its front contract is a January winter price at USD 3.35, and the curve falls to USD 2.80 by April before climbing back to USD 3.60 the next January. Rolling out of the winter contract looks like a +28.84% annualised roll yield, but that is one seasonal month compounded twelve times. Over the whole curve, rolling costs 6.94% a year. The front number flatters it. The average tells the truth.
- Brent is the textbook backwardation case. Spot is USD 82.40, the front contract is USD 82.10, and the back contract two years out is USD 74.90. A long position rolling month to month picks up about 4.91% a year from the slope alone, before the oil price itself moves at all.
- Gold is the opposite. It is cheap to store and nobody needs it urgently, so the curve is a smooth contango at about 3.7% a year, and the implied carry sits in a narrow band around 2.7% to 3.6% a year. Rolling a long gold position is a steady small cost, like paying rent.
- Aluminium is also contango but steeper, 5.46% a year, because storing and financing a tonne of metal costs more than storing an ounce of gold.
- Copper humps. It rises from USD 9,250 to a peak of USD 9,450 in June 2027, then falls to USD 9,180. The front roll yield is -8.03% annualised, yet the average across the curve is +0.54%. Where you sit on the curve matters more than the label.
- Wheat is mixed, up and down with the harvest cycle. It is the reminder that not every curve has a clean name.

One scenario from the demo: steepen Brent by 10% a year around its front contract and the shape flips from backwardation to contango, with the front roll yield going from +8.40% to -1.87% annualised. A parallel shift, by contrast, changes every price and none of the percentages. Shape is about relative prices, not the level.

## How the numbers are defined

- Calendar spread: next price minus front price for a pair of neighbouring contracts.
- Roll yield for a long roll: (front - next) / next. Sell the front, buy the next. In contango you sell cheap and buy dear, so it is negative. Annualised figures compound the step over the months it covers.
- Average roll yield: rolling step by step telescopes to front price over back price, so the average is that ratio annualised over the whole span. I first averaged the annualised step rates instead, and natural gas exposed the mistake. One steep seasonal month compounds to a silly number and poisons the average. The telescoping version is the honest one, and there is a test pinning it down.
- Implied carry: ln(price / spot) divided by years to delivery, using whole months. It bundles storage, financing and convenience yield into one number. Prices alone cannot separate those three, so I do not pretend to.
- Shape: every spread the same sign gives contango or backwardation. One change of sign gives a hump or a trough. More than that is mixed. Moves smaller than 0.05% count as flat, so rounding noise does not rename a curve.

## Honest limits

- Sample data only. The prices are plausible, not real, and they are a snapshot. Real curves move every minute.
- Whole months, not exact dates. Real contracts expire on specific days, and delivery windows differ by exchange. Carry and annualised figures are indicative, not settlement grade.
- Annualising short steps magnifies them. A one month seasonal drop of 10% compounds to a yearly figure nobody should trade on. The reports print the plain percent change next to every annualised number for this reason.
- No contract sizes, margins, fees, taxes or position sizing. Roll yield here is a property of the curve shape, not a return anyone is promised. The spot price moving against you will swamp it.
- Interpolation is a straight line or a constant growth rate between two listed months. It is an estimate for a missing month, not a tradable price, and it will not extrapolate.

## Layout

- `futures_curve_visualiser/model.py` holds the curve and contract types and the validation checks.
- `futures_curve_visualiser/analysis.py` holds the maths: shape, spreads, roll yield, carry, interpolation, scenarios.
- `futures_curve_visualiser/load.py` reads the JSON and CSV forms.
- `futures_curve_visualiser/chart.py` draws the ASCII and SVG charts.
- `futures_curve_visualiser/report.py` renders text, Markdown, CSV and JSON.
- `futures_curve_visualiser/cli.py` is the command line.
- `data/` has the sample curves in JSON and CSV.
- `examples/` has a comparison table, a Brent report, the spreads as CSV, and the SVG chart.
- `tests/` has 84 tests across the maths, loading, charts, reports and CLI.
