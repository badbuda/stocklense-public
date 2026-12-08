import importlib.util
import json
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("owner_fcf",ROOT/"research/fcf/powl_nvt_owner_fcf.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
S=json.loads((ROOT/"data/powl_nvt_owner_fcf_20261208.json").read_text())

class OwnerFCFTests(unittest.TestCase):
    def setUp(self): self.r=m.compute(S)
    def test_powl_reconciliation(self):
        p=self.r["POWL"]
        self.assertAlmostEqual(p["reported_fcf_m"],415.246)
        self.assertAlmostEqual(p["pre_wc_fcf_m"],230.348)
        self.assertAlmostEqual(p["expense_adjusted_pre_wc_fcf_m"],223.558)
    def test_nvt_true_ttm(self):
        n=self.r["NVT"]
        self.assertAlmostEqual(n["reported_fcf_m"],678.3)
        self.assertAlmostEqual(n["period"]["wc_cash"],-140.4)
        self.assertAlmostEqual(n["pre_wc_fcf_m"],818.7)
        self.assertAlmostEqual(n["expense_adjusted_pre_wc_fcf_m"],781.1)
    def test_no_double_count_prefunded_notes(self):
        a=self.r["NVT"]["acquisition"]
        self.assertEqual(a["new_debt_at_close_m"],850)
        self.assertEqual(a["total_deal_financing_m"],1650)
        self.assertAlmostEqual(a["debt_at_close_mechanical_m"],3046.6)
        self.assertAlmostEqual(a["cash_at_close_mechanical_m"],221.8)
        self.assertAlmostEqual(a["net_debt_at_close_mechanical_m"],2824.8)
        self.assertAlmostEqual(a["net_debt_if_max_earnout_paid_without_offset_m"],3374.8)
    def test_interest_stress(self):
        a=self.r["NVT"]["acquisition"]
        self.assertAlmostEqual(a["gross_annual_interest_stress_m"][1]["annual_interest_m"],100.2)
    def test_dilution_reduces_return(self):
        for ticker in ("POWL","NVT"):
            rows=self.r[ticker]["scenarios"]
            self.assertEqual(len(rows),54)
            self.assertGreater(rows[0]["terminal_price_ratio"],rows[3]["terminal_price_ratio"])
    def test_wc_sensitivity_direction(self):
        p,n=self.r["POWL"],self.r["NVT"]
        self.assertGreater(p["wc_sensitivities"][0]["fcf_m"],p["wc_sensitivities"][-1]["fcf_m"])
        self.assertLess(n["wc_sensitivities"][0]["fcf_m"],n["wc_sensitivities"][-1]["fcf_m"])
    def test_fail_closed(self):
        bad=json.loads(json.dumps(S))
        bad["nvt"]["shares_diluted_m"]=0
        with self.assertRaises(ValueError): m.compute(bad)
    def test_no_sbc_double_deduction_in_scenario(self):
        p=self.r["POWL"]
        x=p["scenarios"][0]
        self.assertAlmostEqual(x["terminal_price_ratio"],p["pre_wc_yield"]*1.05**5*18)
if __name__=="__main__": unittest.main()
