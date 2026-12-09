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
    result = replay(sources(), tqqq_0932_override=46.654998779296875)
    assert result["counterfactual"] is True
    assert result["independent_vendor_verified"] is False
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


@pytest.mark.parametrize("price,quantity", [(46.61,15),(46.62,14),(46.81,14),
                                            (46.82,13),(47.01,13),(47.02,12)])
def test_quantity_discontinuity(price, quantity):
    result = replay(sources(), tqqq_0932_override=price)
    assert result["tqqq_buy_qty"] == quantity
    assert result["counterfactual"] is True
    assert result["independent_vendor_verified"] is False


@pytest.mark.parametrize("field,value,error", [
    ("sha256", "not-a-digest", "source hash format"),
    ("url", "https://example.com/v8/finance/chart/QQQ", "source identity"),
    ("bars_utc", {"2026-12-07T14:31": 1}, "invalid selected bars"),
])
def test_reject_malformed_source(field,value,error):
    data = sources()
    data[0][field] = value
    with pytest.raises(ValueError, match=error):
        replay(data)


def test_reject_invalid_counterfactual():
    with pytest.raises(ValueError, match="invalid counterfactual price"):
        replay(sources(), tqqq_0932_override=float("nan"))
