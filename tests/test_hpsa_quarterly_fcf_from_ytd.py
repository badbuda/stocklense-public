import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "research/fcf/hpsa_quarterly_fcf_from_ytd.py"
spec = importlib.util.spec_from_file_location("hpsa_fcf_ytd", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
SNAPSHOT = json.loads((ROOT / "data/hpsa_quarterly_fcf_ytd_2025q1_2026q3.json").read_text())


class HPSAQuarterlyFCFFromYTDTests(unittest.TestCase):
    def test_derives_six_discrete_quarters(self):
        rows = mod.derive_quarters(SNAPSHOT)
        self.assertEqual([x["period"] for x in rows], [
            "2025-Q1", "2025-Q2", "2025-Q3", "2026-Q1", "2026-Q2", "2026-Q3"
        ])

    def test_2025_nine_months_reconcile_to_filing(self):
        rows = [x for x in mod.derive_quarters(SNAPSHOT) if x["fiscal_year"] == 2025]
        self.assertAlmostEqual(sum(x["net_cash_from_operations_m"] for x in rows), -5.103)
        self.assertAlmostEqual(sum(x["net_change_in_non_cash_working_capital_m"] for x in rows), -73.558)
        self.assertAlmostEqual(sum(x["total_capex_m"] for x in rows), 27.048)
        self.assertAlmostEqual(sum(x["reported_fcf_m"] for x in rows), -32.151)
        self.assertAlmostEqual(sum(x["pre_working_capital_fcf_m"] for x in rows), 41.407)

    def test_2026_nine_months_reconcile_including_intangibles(self):
        rows = [x for x in mod.derive_quarters(SNAPSHOT) if x["fiscal_year"] == 2026]
        self.assertAlmostEqual(sum(x["net_cash_from_operations_m"] for x in rows), 81.040)
        self.assertAlmostEqual(sum(x["net_change_in_non_cash_working_capital_m"] for x in rows), -45.547)
        self.assertAlmostEqual(sum(x["ppe_capex_m"] for x in rows), 21.533)
        self.assertAlmostEqual(sum(x["intangible_capex_m"] for x in rows), 1.921)
        self.assertAlmostEqual(sum(x["total_capex_m"] for x in rows), 23.454)
        self.assertAlmostEqual(sum(x["reported_fcf_m"] for x in rows), 57.586)
        self.assertAlmostEqual(sum(x["pre_working_capital_fcf_m"] for x in rows), 103.133)

    def test_q2_q3_2026_are_derived_by_ytd_differences(self):
        rows = {x["period"]: x for x in mod.derive_quarters(SNAPSHOT)}
        self.assertAlmostEqual(rows["2026-Q2"]["net_cash_from_operations_m"], -6.400)
        self.assertAlmostEqual(rows["2026-Q2"]["net_change_in_non_cash_working_capital_m"], -44.266)
        self.assertAlmostEqual(rows["2026-Q2"]["total_capex_m"], 6.244)
        self.assertAlmostEqual(rows["2026-Q3"]["net_cash_from_operations_m"], 76.087)
        self.assertAlmostEqual(rows["2026-Q3"]["net_change_in_non_cash_working_capital_m"], 22.685)
        self.assertAlmostEqual(rows["2026-Q3"]["total_capex_m"], 8.523)

    def test_missing_ytd_quarter_fails_closed(self):
        broken = dict(SNAPSHOT)
        broken["ytd_periods"] = [x for x in SNAPSHOT["ytd_periods"] if not (x["fiscal_year"] == 2026 and x["ytd_months"] == 6)]
        with self.assertRaises(ValueError):
            mod.derive_quarters(broken)


if __name__ == "__main__":
    unittest.main()
