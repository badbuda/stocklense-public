import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / "research/valuation/ai_infra_10x_reverse_valuation.py"
spec = importlib.util.spec_from_file_location("reverse_valuation", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class ReverseValuationTests(unittest.TestCase):
    def setUp(self):
        self.company = {
            "ticker": "TEST", "company": "Test Co", "currency": "USD",
            "market_cap": 10.0, "price_to_sales": 4.0, "ttm_revenue": 2.5,
        }

    def test_same_multiple_no_dilution_means_tenfold_revenue(self):
        row = mod.scenario(self.company, years=10, exit_ps=4.0, annual_dilution=0.0)
        self.assertAlmostEqual(row["required_revenue_multiple_vs_today"], 10.0)
        self.assertAlmostEqual(row["required_revenue_cagr"], 10 ** 0.1 - 1)
        self.assertAlmostEqual(row["target_market_cap_10x_per_share"], 100.0)

    def test_multiple_compression_increases_revenue_hurdle(self):
        same = mod.scenario(self.company, years=10, exit_ps=4.0, annual_dilution=0.0)
        compressed = mod.scenario(self.company, years=10, exit_ps=2.0, annual_dilution=0.0)
        self.assertEqual(compressed["required_revenue_multiple_vs_today"], 2 * same["required_revenue_multiple_vs_today"])

    def test_dilution_increases_required_equity_value_and_revenue(self):
        no_dilution = mod.scenario(self.company, years=10, exit_ps=4.0, annual_dilution=0.0)
        diluted = mod.scenario(self.company, years=10, exit_ps=4.0, annual_dilution=0.03)
        self.assertGreater(diluted["target_market_cap_10x_per_share"], no_dilution["target_market_cap_10x_per_share"])
        self.assertAlmostEqual(diluted["share_count_factor"], 1.03 ** 10)

    def test_invalid_inputs_fail_closed(self):
        with self.assertRaises(ValueError):
            mod.scenario(self.company, years=0, exit_ps=4.0, annual_dilution=0.0)
        with self.assertRaises(ValueError):
            mod.scenario(self.company, years=10, exit_ps=0.0, annual_dilution=0.0)
        with self.assertRaises(ValueError):
            mod.scenario(self.company, years=10, exit_ps=4.0, annual_dilution=-0.01)

    def test_scenario_grid_dimensions(self):
        snap = {"companies": [self.company, {**self.company, "ticker": "TEST2"}]}
        rows = mod.build_scenarios(snap, horizons=(5, 10), exit_multiples=(3, 5), dilution_rates=(0, .03))
        self.assertEqual(len(rows), 16)
        self.assertEqual({r["ticker"] for r in rows}, {"TEST", "TEST2"})


if __name__ == "__main__":
    unittest.main()
