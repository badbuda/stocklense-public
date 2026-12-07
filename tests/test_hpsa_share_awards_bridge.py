import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "research/fcf/hpsa_share_awards_bridge.py"
spec = importlib.util.spec_from_file_location("hpsa_share_awards_bridge", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
SNAPSHOT = json.loads((ROOT / "data/hpsa_share_awards_2026q3.json").read_text())


class HPSAShareAwardsBridgeTests(unittest.TestCase):
    def test_dsu_cash_settlement_matches_unit_price_and_liability_bridge(self):
        result = mod.calculate_award_bridge(SNAPSHOT)
        self.assertAlmostEqual(result["dsu_cash_settlement_m"], 14.150488, places=6)
        self.assertAlmostEqual(result["dsu_cash_settlement_m"], result["dsu_liability_implied_settlement_m"], places=3)

    def test_psu_rsu_settlement_is_explicitly_inferred(self):
        result = mod.calculate_award_bridge(SNAPSHOT)
        self.assertTrue(result["psu_rsu_settlement_is_inferred"])
        self.assertAlmostEqual(result["psu_rsu_cash_settlement_m"], 10.370)

    def test_award_expense_reconciles_to_cash_flow_addback(self):
        result = mod.calculate_award_bridge(SNAPSHOT)
        self.assertAlmostEqual(result["share_based_compensation_expense_m"], 26.550)

    def test_combined_liability_rollforward_reconciles(self):
        result = mod.calculate_award_bridge(SNAPSHOT)
        self.assertAlmostEqual(result["opening_award_liabilities_m"], 33.762)
        self.assertAlmostEqual(result["closing_award_liabilities_m"], 35.792)
        self.assertAlmostEqual(result["net_award_liability_increase_m"], 2.030)

    def test_pre_wc_fcf_has_two_distinct_award_adjustments(self):
        result = mod.calculate_award_bridge(SNAPSHOT)
        self.assertAlmostEqual(result["cash_settlement_adjusted_pre_working_capital_fcf_m"], 78.612512)
        self.assertAlmostEqual(result["expense_adjusted_pre_working_capital_fcf_m"], 76.583)
        self.assertAlmostEqual(
            result["cash_settlement_adjusted_pre_working_capital_fcf_m"]
            - result["expense_adjusted_pre_working_capital_fcf_m"],
            result["net_award_liability_increase_m"],
            places=3,
        )
        self.assertAlmostEqual(result["reported_fcf_unchanged_m"], 57.586)

    def test_invalid_dsu_settlement_fails_closed(self):
        broken = json.loads(json.dumps(SNAPSHOT))
        broken["dsus"]["settlement_price_cad"] = 300.0
        with self.assertRaises(ValueError):
            mod.calculate_award_bridge(broken)


if __name__ == "__main__":
    unittest.main()
