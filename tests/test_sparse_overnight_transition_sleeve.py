"""Regression tests for the sparse overnight transition sleeve; offline only."""
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from observed_etf_two_question_audit import _run as frozen_run
from research.sparse_overnight_transition_sleeve import (
    LCG, detect_events, load, matched_placebo, run, target,
)


class SparseOvernightTransitionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load()["daily"]
        cls.events, cls.records = detect_events(cls.rows)

    def test_prior_session_timestamps(self):
        self.assertEqual(len(self.rows), 4191)
        self.assertTrue(all(
            row["signal"] == self.rows[i-1]["date"]
            for i, row in enumerate(self.rows) if i > 0
        ))

    def test_exact_sparse_event_cohort(self):
        self.assertEqual(len(self.events), 14)
        self.assertEqual([r["date"] for r in self.records], [
            "2010-06-14", "2011-10-14", "2011-12-02",
            "2016-03-10", "2016-05-04", "2018-11-08",
            "2019-01-03", "2019-01-11", "2019-01-22",
            "2019-02-01", "2019-02-05", "2020-05-06",
            "2022-04-19", "2022-05-05",
        ])
        self.assertFalse(any(r["date"] >= "2023-01-01" for r in self.records))

    def test_baseline_exact_path_parity(self):
        result = run(self.rows, set())
        reference = frozen_run(self.rows, variant="frozen")
        self.assertEqual(result["orders"], 147)
        self.assertAlmostEqual(result["ending_equity"], round(reference["navs"][-1], 2), places=2)
        for a, b in zip(result["navs"], reference["navs"]):
            self.assertAlmostEqual(a, b, places=7)

    def test_overlay_weight_conservation(self):
        base = target(2.0)
        shifted = {"QQQ": base["QQQ"]-.05, "TQQQ": base["TQQQ"]+.05}
        self.assertAlmostEqual(sum(base.values()), .985)
        self.assertAlmostEqual(sum(shifted.values()), .985)
        self.assertAlmostEqual(shifted["QQQ"]+3*shifted["TQQQ"], 2.07)
        self.assertGreaterEqual(min(shifted.values()), 0)

    def test_fixed_overlay_result(self):
        base, overlay = run(self.rows, set()), run(self.rows, self.events)
        self.assertEqual(overlay["orders"]-base["orders"], 46)
        self.assertAlmostEqual(overlay["ending_equity"], 27299877.43, delta=.02)
        self.assertGreater(overlay["ending_equity"], base["ending_equity"])

    def test_delay_and_reverse_controls(self):
        base = run(self.rows, set())["ending_equity"]
        self.assertLess(run(self.rows, self.events, delay=1)["ending_equity"], base)
        self.assertLess(run(self.rows, self.events, direction=-1)["ending_equity"], base)

    def test_placebo_matching_and_reproducibility(self):
        a = matched_placebo(self.rows, self.events, LCG(62026))
        b = matched_placebo(self.rows, self.events, LCG(62026))
        self.assertEqual(a, b)
        self.assertTrue(a.isdisjoint(self.events))
        self.assertEqual(len(a), len(self.events))
        actual = Counter((self.rows[i]["date"][:4], float(self.rows[i]["l"])) for i in self.events)
        placebo = Counter((self.rows[i]["date"][:4], float(self.rows[i]["l"])) for i in a)
        self.assertEqual(actual, placebo)


if __name__ == "__main__":
    unittest.main()
