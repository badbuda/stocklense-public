import json
import pytest
from research.dec07_quote_replay import ROOT, replay


def sources():
    return json.loads((ROOT/"input.json").read_text())["sources"]


def test_monday_drift():
    r = replay(sources())
    assert r["price_status"] == "BLOCKED"
    assert r["differences"] == [["TQQQ","09:32",46.654998779296875,46.935001373291016,14,13]]
    assert r["gap_bps"] == pytest.approx(62.755885)
    assert r["delta"] == pytest.approx(-3.913408)
    assert r["paper"] == pytest.approx(101018.076909,abs=1e-6)


def test_receipt_price_restores_quantity_and_nav():
    data = sources()
    for s in data:
        if s["symbol"] == "TQQQ":
            s["bars_utc"]["2026-12-07T14:32"] = 46.654998779296875
    result = replay(data)
    assert result["differences"] == []
    assert abs(result["delta"]) < 1e-7


def test_window_conflict():
    data = sources()
    data[0]["bars_utc"]["2026-12-07T14:31"] += 1
    with pytest.raises(ValueError,match="window conflict"):
        replay(data)


def test_missing_source():
    with pytest.raises(ValueError,match="source coverage"):
        replay(sources()[1:])
