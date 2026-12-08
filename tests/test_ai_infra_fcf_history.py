import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / "research/fcf/ai_infra_fcf_history.py"
spec = importlib.util.spec_from_file_location("fcf_history", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FCFHistoryTests(unittest.TestCase):
    def test_reported_and_pre_wc_fcf(self):
        row = mod.calculate_period({
            "ticker":"T", "company":"Test", "currency":"USD", "series_basis":"FY",
            "period":"FY1", "period_order":1, "period_months":12,
            "net_cash_from_operations_m":100.0, "net_change_in_operating_working_capital_m":20.0,
            "capital_expenditures_m":10.0, "proceeds_from_asset_sales_m":1.0
        })
        self.assertAlmostEqual(row["reported_fcf_m"], 91.0)
        self.assertAlmostEqual(row["pre_working_capital_fcf_m"], 71.0)

    def test_growth_only_compares_same_ticker_and_basis(self):
        snapshot = {"periods":[
            {"ticker":"P","company":"P","currency":"USD","series_basis":"FY","period":"FY24","period_order":1,"period_months":12,"net_cash_from_operations_m":100,"net_change_in_operating_working_capital_m":0,"capital_expenditures_m":10,"proceeds_from_asset_sales_m":0},
            {"ticker":"P","company":"P","currency":"USD","series_basis":"FY","period":"FY25","period_order":2,"period_months":12,"net_cash_from_operations_m":120,"net_change_in_operating_working_capital_m":0,"capital_expenditures_m":10,"proceeds_from_asset_sales_m":0},
            {"ticker":"P","company":"P","currency":"USD","series_basis":"9M","period":"9M26","period_order":3,"period_months":9,"net_cash_from_operations_m":150,"net_change_in_operating_working_capital_m":0,"capital_expenditures_m":10,"proceeds_from_asset_sales_m":0}
        ]}
        rows = mod.build_history(snapshot)
        fy25 = next(x for x in rows if x["period"] == "FY25")
        nine_month = next(x for x in rows if x["period"] == "9M26")
        self.assertAlmostEqual(fy25["pre_wc_fcf_growth_vs_prior_same_basis"], 110/90 - 1)
        self.assertIsNone(nine_month["pre_wc_fcf_growth_vs_prior_same_basis"])

    def test_historical_panel_counts(self):
        import json
        path = Path(__file__).resolve().parents[1] / "data/ai_infra_fcf_history_20241231_to_20260930.json"
        rows = mod.build_history(json.loads(path.read_text()))
        self.assertEqual(len(rows), 7)
        powell = [x for x in rows if x["ticker"] == "POWL"]
        self.assertEqual(len(powell), 3)
        self.assertGreater(powell[-1]["pre_working_capital_fcf_m"], powell[0]["pre_working_capital_fcf_m"])
        hps = [x for x in rows if x["ticker"] == "HPS.A"]
        self.assertIsNone(hps[-1]["reported_fcf_growth_vs_prior_same_basis"])
        self.assertAlmostEqual(hps[-1]["reported_fcf_m"], 57.586)
        self.assertAlmostEqual(hps[-1]["pre_working_capital_fcf_m"], 103.133)
        self.assertAlmostEqual(hps[-1]["pre_wc_fcf_growth_vs_prior_same_basis"] * 100, 149.071413, places=5)


if __name__ == "__main__":
    unittest.main()
