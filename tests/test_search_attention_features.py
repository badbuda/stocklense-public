import unittest
import hashlib
import json
import tempfile
from pathlib import Path

from research.search_attention.archive import archive_google_trends_snapshot
from research.search_attention.ingest_csv import ingest_csv_bytes
from research.search_attention.features import (
    aggregate_group_features,
    compute_attention_features,
    parse_google_trends_csv,
    records_available_asof,
)


META = {
    "source": "google_trends_ui_csv",
    "geo": "US",
    "timeframe": "weekly_5y",
    "property": "web",
    "query_type": "search_term",
    "retrieved_at": "2026-12-07T17:00:00Z",
    "scale_method": "ui_0_100",
    "anchor_term": "stock market",
    "batch_id": "crisis-01",
}


class SearchAttentionTests(unittest.TestCase):
    def test_parse_csv_preamble_anchor_and_censored_values(self):
        csv_text = """Category: All categories
Time range: 2026-11-15 2026-11-29
Week,stock market,recession,credit crunch
2026-11-15,100,0,<1
2026-11-22,96,12,4
2026-11-29,91,18,0
"""
        rows = parse_google_trends_csv(csv_text, META)
        recession = [row for row in rows if row["term"] == "recession"]
        credit = [row for row in rows if row["term"] == "credit crunch"]
        self.assertEqual(len(rows), 9)
        self.assertIsNone(recession[0]["interest_index"])
        self.assertTrue(recession[0]["is_censored"])
        self.assertEqual(recession[1]["interest_index"], 12.0)
        self.assertIsNone(credit[0]["interest_index"])
        self.assertEqual(rows[0]["available_at"], "2026-12-07T17:00:00+00:00")
        self.assertEqual(len(rows[0]["source_snapshot_sha256"]), 64)
        self.assertTrue(all(row["source_snapshot_sha256"] == rows[0]["source_snapshot_sha256"] for row in rows))
        self.assertTrue(rows[0]["is_historical_backfill"])

    def test_initial_pipeline_rejects_non_weekly_csv(self):
        csv_text = "Month,stock market,recession\\n2026-11-01,100,18\\n"
        with self.assertRaisesRegex(ValueError, "weekly"):
            parse_google_trends_csv(csv_text, {**META, "timeframe": "monthly_5y"})

    def test_ui_csv_requires_anchor_term(self):
        csv_text = "Week,recession,credit crunch\n2026-11-29,18,4\n"
        with self.assertRaisesRegex(ValueError, "anchor_term column"):
            parse_google_trends_csv(csv_text, {**META, "anchor_term": "stock market"})

    def test_features_use_prior_history_only(self):
        dates = [f"2026-{month:02d}-01" for month in range(1, 13)]
        values = [10, 12, 9, 11, 13, 10, 12, 11, 9, 12, 10, 40]
        records = [
            {
                "period_date": d,
                "available_at": "2026-12-07T17:00:00+00:00",
                "term": "recession",
                "geo": "US",
                "property": "web",
                "batch_id": "crisis-01",
                "interest_index": v,
                "is_censored": False,
            }
            for d, v in zip(dates, values)
        ]
        features = compute_attention_features(records, lookback=8, min_history=8, momentum_lag=2)
        latest = features[-1]
        self.assertEqual(latest["history_count"], 8)
        self.assertEqual(latest["momentum_lag_index_points"], 28)
        self.assertIsNotNone(latest["rolling_zscore_prior_only"])
        self.assertTrue(latest["attention_spike"])

        changed_future = records + [{
            **records[-1],
            "period_date": "2027-01-01",
            "interest_index": 99,
        }]
        features_with_future = compute_attention_features(
            changed_future, lookback=8, min_history=8, momentum_lag=2
        )
        self.assertEqual(features, features_with_future[:-1])

    def test_backfill_is_not_available_at_historical_decision_time(self):
        csv_text = "Week,stock market,recession\n2026-11-29,100,18\n"
        rows = parse_google_trends_csv(csv_text, META)
        historical = records_available_asof(rows, "2026-12-01T00:00:00Z")
        current = records_available_asof(rows, "2026-12-08T00:00:00Z")
        self.assertEqual(historical, [])
        self.assertEqual(len(current), 2)

    def test_group_features_preserve_coverage_and_breadth(self):
        features = [
            {"period_date": "2026-11-29", "geo": "US", "property": "web", "term": "recession",
             "rolling_zscore_prior_only": 2.0, "attention_spike": True},
            {"period_date": "2026-11-29", "geo": "US", "property": "web", "term": "credit crunch",
             "rolling_zscore_prior_only": 1.0, "attention_spike": False},
            {"period_date": "2026-11-29", "geo": "US", "property": "web", "term": "bank failure",
             "rolling_zscore_prior_only": None, "attention_spike": False},
        ]
        result = aggregate_group_features(
            features, {"crisis": ["recession", "credit crunch", "bank failure"]}
        )[0]
        self.assertEqual(result["term_count"], 3)
        self.assertEqual(result["valid_zscore_count"], 2)
        self.assertAlmostEqual(result["coverage"], 2 / 3)
        self.assertEqual(result["breadth_above_threshold"], 0.5)
        self.assertEqual(result["spike_count"], 1)

    def test_archive_preserves_exact_bytes_and_sha256(self):
        raw = b"\xef\xbb\xbfWeek,stock market,recession\r\n2026-11-29,100,18\r\n"
        with tempfile.TemporaryDirectory() as temp_dir:
            result = archive_google_trends_snapshot(raw, META, temp_dir)
            stored = Path(result["csv_path"]).read_bytes()
            sidecar = json.loads(Path(result["metadata_path"]).read_text(encoding="utf-8"))
        expected = hashlib.sha256(raw).hexdigest()
        self.assertEqual(stored, raw)
        self.assertEqual(result["sha256"], expected)
        self.assertEqual(sidecar["source_snapshot_sha256"], expected)

    def test_ingest_csv_archives_and_emits_parsed_rows(self):
        raw = b"Week,stock market,recession\n2026-11-29,100,18\n"
        with tempfile.TemporaryDirectory() as temp_dir:
            parsed = Path(temp_dir) / "parsed" / "observations.json"
            result = ingest_csv_bytes(raw, META, Path(temp_dir) / "archive", parsed)
            saved = json.loads(parsed.read_text(encoding="utf-8"))
        self.assertEqual(result["row_count"], 2)
        self.assertEqual(len(saved), 2)
        self.assertEqual(saved[0]["source_snapshot_sha256"], result["source_snapshot_sha256"])

    def test_pre_registered_cohorts_have_explicit_types_and_anchors(self):
        root = Path(__file__).resolve().parents[1]
        registry_path = root / "research" / "data" / "search_attention_term_registry_20261207.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        cohorts = registry["cohorts"]
        self.assertEqual(len(cohorts), 7)
        for cohort in cohorts:
            self.assertIn(cohort["query_type"], {"search_term", "topic"})
            self.assertIn(cohort["anchor_term"], cohort["terms"])
            self.assertLessEqual(len(cohort["terms"]), 50)
            self.assertEqual(len(cohort["terms"]), len(set(cohort["terms"])))


if __name__ == "__main__":
    unittest.main()
