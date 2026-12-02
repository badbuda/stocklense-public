import pytest

from research.epoch5_execution_bridge import main


def test_same_capital_execution_comparison_replays_five_sessions():
    result = main()
    rows = result["sessions"]
    assert len(rows) == 5
    assert rows[-2]["archived_adjusted_open_research"] == pytest.approx(103301.681682, abs=1e-6)
    last = rows[-1]
    assert (last["day"], last["minute_trades_to_date"], result["signal_change_only_trades"]) == ("2026-12-01", 10, 2)
    assert last["minute_at_last_minute_close"] == pytest.approx(last["published"], abs=1e-6)
    assert last["daily_at_nasdaq_close"] == pytest.approx(105666.810073, abs=1e-6)
    assert last["signal_change_only_at_nasdaq_close"] == pytest.approx(105619.555906, abs=1e-6)
