from datetime import datetime, timezone
from copy import deepcopy
import pytest

from stocklens import paper
from infra.aws import sl13_gap_hold_projection as gap


def state():
    s = paper.new_state()
    s.update({"cash": 1617.5747229124154, "shares": {"QQQ": 135, "TQQQ": 265},
              "last_mark_session": "2026-12-15", "last_executed_signal_date": "2026-12-14",
              "last_equity": 97541.9787527586, "peak_equity": 106498.56954511498,
              "cumulative_fees": 21.118155803117368,
              "cumulative_slippage_cost": 105.4925232009707, "trade_count": 12})
    return s


def market(day, *, div=0.0, split=0.0, qqq=630.0):
    prices = {"QQQ": qqq, "TQQQ": 44.0}
    return paper.SessionMarket(day, prices.copy(), prices.copy(), prices.copy(),
                               {"QQQ": div, "TQQQ": 0.0},
                               {"QQQ": split, "TQQQ": 0.0})


def run(markets, *, anchor=None, now=None):
    return gap.project(anchor_state=state() if anchor is None else anchor,
                       anchor_session="2026-12-15", resume_session="2026-12-18",
                       asof_utc=now or datetime(2026, 12, 18, 12, tzinfo=timezone.utc),
                       markets=markets)


def test_two_gap_days_preserve_shares_cash_fees_trade_count_and_source():
    anchor = state()
    before = deepcopy(anchor)
    r = run([market("2026-12-16"), market("2026-12-17", qqq=640)], anchor=anchor)
    assert anchor == before
    p = r["projected_state_not_authorized_for_execution"]
    assert p["shares"] == anchor["shares"]
    assert p["cash"] == anchor["cash"]
    assert p["last_equity"] == pytest.approx(anchor["cash"] + 135*640 + 265*44)
    assert p["trade_count"] == 12
    assert p["last_executed_signal_date"] == "2026-12-14"
    assert p["initial_equity"] == 100000
    assert r["historical_receipts_created"] is False
    assert r["recovery_authorized"] is False
    assert r["continuous_paper_performance_verified"] is False


def test_corporate_actions_applied_without_inventing_trades():
    r = run([market("2026-12-16", div=1, split=2), market("2026-12-17")])
    p = r["projected_state_not_authorized_for_execution"]
    assert p["shares"]["QQQ"] == 270
    assert p["cash"] == pytest.approx(state()["cash"] + 270)
    assert p["trade_count"] == 12
    assert r["rows"][0]["dividends_credited"] == 270


@pytest.mark.parametrize("days", [[], ["2026-12-16"], ["2026-12-17", "2026-12-16"],
                                  ["2026-12-16", "2026-12-16"]])
def test_missing_or_unordered_quotes_block(days):
    with pytest.raises(ValueError, match="INCOMPLETE_OR_UNORDERED_GAP_QUOTES"):
        run([market(day) for day in days])


def test_open_passed_blocks_retroactive_recovery():
    with pytest.raises(ValueError, match="RESUME_OPEN_ALREADY_PASSED"):
        run([market("2026-12-16"), market("2026-12-17")],
            now=datetime(2026, 12, 18, 14, 30, tzinfo=timezone.utc))


def test_incomplete_gap_session_blocks_even_with_injected_prices():
    with pytest.raises(ValueError, match="GAP_SESSION_NOT_COMPLETED"):
        run([market("2026-12-16"), market("2026-12-17")],
            now=datetime(2026, 12, 17, 20, tzinfo=timezone.utc))


def test_invalid_anchor_does_not_reset():
    s = state()
    s["cash"] = -10
    with pytest.raises(ValueError, match="INVALID_ANCHOR_ECONOMICS"):
        run([market("2026-12-16"), market("2026-12-17")], anchor=s)
