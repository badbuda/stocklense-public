import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "research/fcf/hpsa_ttm_equity_fcf.py"
spec = importlib.util.spec_from_file_location("hpsa_ttm_equity_fcf", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
SNAPSHOT = json.loads((ROOT / "data/hpsa_ttm_equity_fcf_20261208.json").read_text())


class HPSATTMEquityFCFTests(unittest.TestCase):
    def setUp(self):
        self.result = mod.compute(SNAPSHOT)

    def test_ttm_period_bridge(self):
        t = self.result["ttm"]
        self.assertAlmostEqual(t["net_cash_from_operations_m"], 113.091)
        self.assertAlmostEqual(t["capex_m"], 32.136)
        self.assertAlmostEqual(t["reported_fcf_pre_interest_m"], 80.955)
        self.assertAlmostEqual(t["working_capital_change_m"], -36.042)

    def test_interest_and_lease_cash_payments_are_subtracted_for_equity_fcf(self):
        t = self.result["ttm"]
        self.assertAlmostEqual(t["cash_interest_paid_m"], 12.209)
        self.assertAlmostEqual(t["lease_payments_m"], 6.217)
        self.assertAlmostEqual(t["cash_to_equity_fcf_after_interest_and_leases_m"], 62.529)

    def test_share_based_comp_is_an_economic_cost_not_double_counted(self):
        t = self.result["ttm"]
        self.assertAlmostEqual(t["share_based_compensation_expense_m"], 35.592)
        self.assertAlmostEqual(t["sbc_adjusted_pre_working_capital_fcf_m"], 81.405)
        self.assertAlmostEqual(t["normalized_cash_to_equity_fcf_m"], 62.979)

    def test_per_share_and_market_multiples(self):
        m = self.result["market"]
        p = self.result["per_share_and_multiples"]
        self.assertAlmostEqual(m["market_cap_m"], 2149.791176, places=5)
        self.assertAlmostEqual(m["enterprise_value_including_leases_m"], 2563.181176, places=5)
        self.assertAlmostEqual(p["normalized_cash_to_equity_fcf_per_share_cad"], 5.290164, places=5)
        self.assertAlmostEqual(p["normalized_cash_to_equity_fcf_yield_pct"], 2.9295, places=3)
        self.assertAlmostEqual(p["price_to_normalized_cash_to_equity_fcf"], 34.1350, places=3)
        self.assertAlmostEqual(p["ev_to_adjusted_ebitda"], 11.8086, places=3)

    def test_ten_x_hurdle_is_explicit_and_high(self):
        rows = self.result["ten_x_hurdle"]
        base = next(x for x in rows if x["terminal_price_to_fcf"] == 22)
        self.assertAlmostEqual(base["required_fcf_per_share_cad"], 82.081818, places=5)
        self.assertAlmostEqual(base["required_10y_fcf_per_share_cagr_pct"], 31.5460, places=3)

    def test_scenario_grid_has_all_horizons_and_multiples(self):
        self.assertEqual(len(self.result["scenarios"]["5"]), 9)
        self.assertEqual(len(self.result["scenarios"]["10"]), 9)


if __name__ == "__main__":
    unittest.main()
