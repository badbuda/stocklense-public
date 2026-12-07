import importlib.util
import csv
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "research/analyze_hpsa_quarterly_panel.py"
spec = importlib.util.spec_from_file_location("hpsa_panel", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
PANEL = json.loads((ROOT / "research/data/hpsa_quarterly_panel_2023q4_2026q3.json").read_text())


class HPSAQuarterlyPanelTests(unittest.TestCase):
    def test_has_twelve_consecutive_quarters(self):
        rows = mod.analyze(PANEL)
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["period"], "2023-Q4")
        self.assertEqual(rows[-1]["period"], "2026-Q3")

    def test_company_reported_margin_and_cash_conversion(self):
        rows = mod.analyze(PANEL)
        q = rows[-1]
        self.assertAlmostEqual(q["adjusted_ebitda_margin_pct"], 100 * 84.045 / 446.263, places=8)
        self.assertAlmostEqual(q["cfo_to_adjusted_ebitda_pct"], 100 * 76.087 / 84.045, places=8)

    def test_ttm_metrics_for_latest_quarter(self):
        q = mod.analyze(PANEL)[-1]
        self.assertAlmostEqual(q["ttm_sales"], 1289.997, places=3)
        self.assertAlmostEqual(q["ttm_adjusted_ebitda"], 217.060, places=3)
        self.assertAlmostEqual(q["ttm_operating_cash_flow"], 113.091, places=3)
        self.assertAlmostEqual(q["ttm_cfo_to_adjusted_ebitda_pct"], 100 * 113.091 / 217.060, places=8)

    def test_yoy_growth_uses_same_quarter_prior_year(self):
        q = mod.analyze(PANEL)[-1]
        self.assertAlmostEqual(q["sales_yoy_pct"], 100 * (446.263 / 218.341 - 1), places=8)
        self.assertAlmostEqual(q["adjusted_ebitda_yoy_pct"], 100 * (84.045 / 30.290 - 1), places=8)

    def test_csv_writer_accepts_optional_source_provenance_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "panel.json"
            input_path.write_text(json.dumps(PANEL))
            output_dir = root / "out"
            mod.write_outputs(input_path, output_dir)
            with (output_dir / "hpsa_12q_operating_cash_conversion.csv").open(newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 12)
            self.assertEqual(rows[7]["fx_source_id"], "HAMMOND_Q3_2026")
            self.assertIn("fx_note", rows[7])

    def test_duplicate_periods_fail_closed(self):
        broken = dict(PANEL)
        broken["series"] = list(PANEL["series"])
        broken["series"][1] = dict(broken["series"][0])
        with self.assertRaises(ValueError):
            mod.analyze(broken)


if __name__ == "__main__":
    unittest.main()
