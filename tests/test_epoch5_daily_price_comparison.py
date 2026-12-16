import csv
import json
from pathlib import Path

from research.epoch5_daily_price_comparison import compare


def test_reproduce_pinned_cross_source_result():
    root = Path(__file__).resolve().parents[1] / "research/reports/epoch5_dec15_price_check"
    with (root / "sessions.csv").open() as stream:
        actual = compare(root, list(csv.DictReader(stream)))
    expected = json.loads((root / "result.json").read_text())
    assert actual == expected
