import copy
import importlib.util
import json
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("release_study",ROOT/"research/hps_dated_release_study.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
D=json.loads((ROOT/"research/data/hps_dated_release_20261208.json").read_text())

class TestDatedReleases(unittest.TestCase):
    def test_coverage(self):
        r=m.study(D)
        self.assertEqual(len(r["rows"]),12)
        self.assertEqual(r["next_quarter_pairs"],7)
        self.assertEqual(r["acceleration_pairs"],6)
        self.assertEqual(r["strict_pit_eligible"],0)
    def test_no_same_day(self):
        self.assertEqual(len(m.asof(D,"2026-03-19")),8)
        self.assertEqual(len(m.asof(D,"2026-03-20")),9)
    def test_no_comparative_overwrite(self):
        rows=m.asof(D,"2026-03-20")
        self.assertEqual(rows[4]["adjusted_ebitda"],32.548)
        self.assertIsNone(rows[0]["adjusted_ebitda"])
        self.assertIsNone(rows[5]["cfo"])
    def test_known_growth(self):
        r=m.study(D)
        self.assertAlmostEqual(r["rows"][-1]["sales_yoy_pct"],104.38809018919946,places=3)
    def test_future_mutation_does_not_change_asof(self):
        b=copy.deepcopy(D)
        b["records"][-1]["sales"]=1
        self.assertEqual(m.asof(D,"2026-08-01"),m.asof(b,"2026-08-01"))
    def test_mixed_scope_rejected(self):
        b=copy.deepcopy(D)
        b["records"][-1].update(backlog_yoy=61.1,backlog_scope="power_magnetics")
        with self.assertRaises(ValueError): m.study(b)
    def test_gap_rejected(self):
        b=copy.deepcopy(D)
        del b["records"][2]
        with self.assertRaises(ValueError): m.study(b)
    def test_labels_later_than_features(self):
        for p in m.study(D)["pairs"]: self.assertGreater(p["target_available_date"],p["feature_date"])
