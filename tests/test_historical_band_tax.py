from research.historical_band_tax import build
import pytest


def test_fx_uses_previous_available_date_and_prices_use_daily_open():
    row = dict(date="2026-12-07",signal="2026-12-04",l=1.25,qo=100,qc=101,to=40,tc=41)
    events = build([row], {"2026-12-04":3.2,"2026-12-07":9.0})
    assert events[0]["fx_age"] == 3
    assert events[0]["fx_ils_per_usd"] == 3.2
    assert events[0]["qqq_0931"] == events[0]["qqq_0932"] == 100
    with pytest.raises(ValueError,match="Nonconsecutive"):
        build([row,dict(row,date="2026-12-08")],{"2026-12-04":3.2})
