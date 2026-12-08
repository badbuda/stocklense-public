import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / "research/fcf/ai_infra_fcf_bridge.py"
spec = importlib.util.spec_from_file_location("fcf_bridge", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FCFBridgeTests(unittest.TestCase):
    def setUp(self):
        self.company = {
            "ticker": "TEST", "company": "Test Co", "currency": "USD",
            "reporting_period_end": "2026-09-30", "period_months": 9,
            "net_cash_from_operations_m": 100.0,
            "net_change_in_operating_working_capital_m": -20.0,
            "capital_expenditures_m": 10.0, "proceeds_from_asset_sales_m": 2.0,
            "market_cap_m": 1000.0, "diluted_shares_m": 100.0,
            "share_based_compensation_9m_m": 5.0,
            "share_based_compensation_classification": "equity_settled"
        }

    def test_reported_fcf_bridge(self):
        row = mod.bridge(self.company)
        self.assertAlmostEqual(row["reported_fcf_m"], 92.0)
        self.assertAlmostEqual(row["annualized_reported_fcf_m"], 92.0 * 4 / 3)

    def test_working_capital_sign_convention(self):
        row = mod.bridge(self.company)
        self.assertAlmostEqual(row["pre_working_capital_cfo_m"], 120.0)
        self.assertAlmostEqual(row["pre_working_capital_fcf_m"], 112.0)
        self.assertGreater(row["pre_working_capital_fcf_m"], row["reported_fcf_m"])
        self.company["net_change_in_operating_working_capital_m"] = 20.0
        source = mod.bridge(self.company)
        self.assertAlmostEqual(source["pre_working_capital_cfo_m"], 80.0)
        self.assertLess(source["pre_working_capital_fcf_m"], source["reported_fcf_m"])

    def test_fcf_per_share_uses_diluted_shares(self):
        row = mod.bridge(self.company)
        self.assertAlmostEqual(row["annualized_reported_fcf_per_diluted_share"], row["annualized_reported_fcf_m"] / 100.0)

    def test_fcf_yield_uses_market_cap(self):
        row = mod.bridge(self.company)
        self.assertAlmostEqual(row["reported_fcf_yield"], row["annualized_reported_fcf_m"] / 1000.0)

    def test_sbc_is_disclosed_but_not_double_deducted(self):
        row = mod.bridge(self.company)
        self.assertEqual(row["share_based_compensation_m"], 5.0)
        self.assertEqual(row["share_based_compensation_classification"], "equity_settled")
        self.assertAlmostEqual(row["reported_fcf_m"], 92.0)

    def test_hps_intangible_capex_is_included_in_total(self):
        import json
        path = Path(__file__).resolve().parents[1] / "data/ai_infra_fcf_snapshot_20261207.json"
        snapshot = json.loads(path.read_text())
        hps = next(x for x in snapshot["companies"] if x["ticker"] == "HPS.A")
        row = mod.bridge(hps)
        self.assertAlmostEqual(row["capital_expenditures_m"], 23.454)
        self.assertAlmostEqual(row["reported_fcf_m"], 57.586)
        self.assertAlmostEqual(row["pre_working_capital_fcf_m"], 103.133)
        self.assertAlmostEqual(row["reported_fcf_yield"] * 100, 3.5220795107, places=8)
        hps["capital_expenditures_m"] = 21.533
        with self.assertRaises(ValueError):
            mod.bridge(hps)

    def test_invalid_inputs_fail_closed(self):
        self.company["period_months"] = 13
        with self.assertRaises(ValueError):
            mod.bridge(self.company)
        self.company["period_months"] = 9
        self.company["diluted_shares_m"] = 0
        with self.assertRaises(ValueError):
            mod.bridge(self.company)


if __name__ == "__main__":
    unittest.main()
