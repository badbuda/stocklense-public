import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "research/fcf/hpsa_quarterly_fcf_from_ytd.py"
spec = importlib.util.spec_from_file_location("hpsa_fcf_ytd", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
SNAPSHOT_6Q = json.loads((ROOT / "data/hpsa_quarterly_fcf_ytd_2025q1_2026q3.json").read_text())
SNAPSHOT_12Q = json.loads((ROOT / "data/hpsa_quarterly_fcf_ytd_2023q3_2026q3.json").read_text())


class HPSAQuarterlyFCFFromYTDTests(unittest.TestCase):
    def test_derives_six_discrete_quarters(self):
        rows = mod.derive_quarters(SNAPSHOT_6Q)
        self.assertEqual([x["period"] for x in rows], [
            "2025-Q1", "2025-Q2", "2025-Q3", "2026-Q1", "2026-Q2", "2026-Q3"
        ])

    def test_2025_nine_months_reconcile_to_filing(self):
        rows = [x for x in mod.derive_quarters(SNAPSHOT_6Q) if x["fiscal_year"] == 2025]
        self.assertAlmostEqual(sum(x["net_cash_from_operations_m"] for x in rows), -5.103)
        self.assertAlmostEqual(sum(x["net_change_in_non_cash_working_capital_m"] for x in rows), -73.558)
        self.assertAlmostEqual(sum(x["total_capex_m"] for x in rows), 27.048)
        self.assertAlmostEqual(sum(x["reported_fcf_m"] for x in rows), -32.151)
        self.assertAlmostEqual(sum(x["pre_working_capital_fcf_m"] for x in rows), 41.407)

    def test_2026_nine_months_reconcile_including_intangibles(self):
        rows = [x for x in mod.derive_quarters(SNAPSHOT_6Q) if x["fiscal_year"] == 2026]
        self.assertAlmostEqual(sum(x["net_cash_from_operations_m"] for x in rows), 81.040)
        self.assertAlmostEqual(sum(x["net_change_in_non_cash_working_capital_m"] for x in rows), -45.547)
        self.assertAlmostEqual(sum(x["ppe_capex_m"] for x in rows), 21.533)
        self.assertAlmostEqual(sum(x["intangible_capex_m"] for x in rows), 1.921)
        self.assertAlmostEqual(sum(x["total_capex_m"] for x in rows), 23.454)
        self.assertAlmostEqual(sum(x["reported_fcf_m"] for x in rows), 57.586)
        self.assertAlmostEqual(sum(x["pre_working_capital_fcf_m"] for x in rows), 103.133)

    def test_derives_twelve_quarters_including_annual_q4_differences(self):
        rows = mod.derive_quarters(SNAPSHOT_12Q)
        self.assertEqual([x["period"] for x in rows], [
            "2023-Q4",
            "2024-Q1", "2024-Q2", "2024-Q3", "2024-Q4",
            "2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4",
            "2026-Q1", "2026-Q2", "2026-Q3",
        ])
        self.assertEqual(len(rows), 12)

    def test_2023_q4_uses_both_filings_and_conservative_availability_date(self):
        row = {x["period"]: x for x in mod.derive_quarters(SNAPSHOT_12Q)}["2023-Q4"]
        self.assertEqual(row["source_ids"], ["HPS_Q3_2024_COMPARATIVE", "HPS_FY2023"])
        self.assertEqual(row["availability_date"], "2024-10-29")
        self.assertAlmostEqual(row["net_cash_from_operations_m"], 20.120)
        self.assertAlmostEqual(row["reported_fcf_m"], 15.255)
        self.assertAlmostEqual(row["pre_working_capital_fcf_m"], 29.204)

    def test_2024_full_year_reconciles_to_annual_filing(self):
        rows = [x for x in mod.derive_quarters(SNAPSHOT_12Q) if x["fiscal_year"] == 2024]
        self.assertAlmostEqual(sum(x["net_cash_from_operations_m"] for x in rows), 64.751)
        self.assertAlmostEqual(sum(x["net_change_in_non_cash_working_capital_m"] for x in rows), -38.090)
        self.assertAlmostEqual(sum(x["total_capex_m"] for x in rows), 40.704)
        self.assertAlmostEqual(sum(x["reported_fcf_m"] for x in rows), 24.047)
        self.assertAlmostEqual(sum(x["pre_working_capital_fcf_m"] for x in rows), 62.137)

    def test_2025_full_year_reconciles_to_annual_filing(self):
        rows = [x for x in mod.derive_quarters(SNAPSHOT_12Q) if x["fiscal_year"] == 2025]
        self.assertAlmostEqual(sum(x["net_cash_from_operations_m"] for x in rows), 26.948)
        self.assertAlmostEqual(sum(x["net_change_in_non_cash_working_capital_m"] for x in rows), -64.053)
        self.assertAlmostEqual(sum(x["total_capex_m"] for x in rows), 35.730)
        self.assertAlmostEqual(sum(x["reported_fcf_m"] for x in rows), -8.782)
        self.assertAlmostEqual(sum(x["pre_working_capital_fcf_m"] for x in rows), 55.271)

    def test_q2_q3_2026_are_derived_by_ytd_differences(self):
        rows = {x["period"]: x for x in mod.derive_quarters(SNAPSHOT_12Q)}
        self.assertAlmostEqual(rows["2026-Q2"]["net_cash_from_operations_m"], -6.400)
        self.assertAlmostEqual(rows["2026-Q2"]["net_change_in_non_cash_working_capital_m"], -44.266)
        self.assertAlmostEqual(rows["2026-Q2"]["total_capex_m"], 6.244)
        self.assertAlmostEqual(rows["2026-Q3"]["net_cash_from_operations_m"], 76.087)
        self.assertAlmostEqual(rows["2026-Q3"]["net_change_in_non_cash_working_capital_m"], 22.685)
        self.assertAlmostEqual(rows["2026-Q3"]["total_capex_m"], 8.523)
        self.assertAlmostEqual(rows["2026-Q3"]["pre_working_capital_fcf_m"], 44.879)

    def test_missing_ytd_quarter_fails_closed(self):
        broken = dict(SNAPSHOT_6Q)
        broken["ytd_periods"] = [
            x for x in SNAPSHOT_6Q["ytd_periods"]
            if not (x["fiscal_year"] == 2026 and x["ytd_months"] == 6)
        ]
        with self.assertRaises(ValueError):
            mod.derive_quarters(broken)


if __name__ == "__main__":
    unittest.main()
