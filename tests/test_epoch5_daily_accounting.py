from datetime import date

import pytest

from infra.aws.epoch5_daily_audit import reconcile
from stocklens import paper


def sample():
    state = paper.new_state()
    start = paper.new_state()
    day = date(2026, 11, 27).isoformat()
    prices = {"QQQ": 600., "TQQQ": 40.}
    market = paper.SessionMarket(day, prices, prices, prices, {}, {})
    signal = {"latest": {"asof_date": "2026-11-25", "qqq_weight": .861875,
                         "tqqq_weight": .123125, "level": 1, "target_leverage": 1.25,
                         "defense_active": False}, "action": "NO_CHANGE"}
    trades = paper.rebalance_if_required(state, signal, market, True)
    row = paper.mark_session(state, signal, market, trades, {"dividends_credited": 0}, True)
    return {"start_state": start, "row": row, "state": state, "trades": trades, "session": day}


def test_reconstructs_genesis_fills():
    reconcile(sample())


@pytest.mark.parametrize("field", ["equity", "cash", "qqq_shares", "cumulative_fees", "cumulative_slippage_cost",
                                    "turnover_notional", "trade_count_session", "slippage_bps", "fee_bps"])
def test_drift_fails_closed(field):
    p = sample()
    p["row"][field] += 1
    with pytest.raises(ValueError):
        reconcile(p)

def test_fill_on_wrong_side_of_reference_fails():
    receipt = sample()
    trade = receipt["trades"][0]
    trade["reference_price"] = trade["modeled_fill_price"] / 0.999
    with pytest.raises(ValueError, match="FILL_DIRECTION"):
        reconcile(receipt)


def test_soak_requires_last_state_transition_before_first_open():
    from datetime import datetime, timedelta, timezone
    from infra.aws.epoch5_daily_audit import ALARMS, alarm_coverage

    start = datetime(2026, 11, 24, 14, 30, tzinfo=timezone.utc)
    now = start + timedelta(days=8)
    alarms = [{"AlarmName": name, "StateValue": "OK", "StateTransitionedTimestamp": start}
              for name in ALARMS]
    assert alarm_coverage(alarms, start, now)
    alarms[0]["StateTransitionedTimestamp"] = start + timedelta(minutes=1)
    assert not alarm_coverage(alarms, start, now)
    del alarms[0]["StateTransitionedTimestamp"]
    assert not alarm_coverage(alarms, start, now)
    with pytest.raises(ValueError, match="ACTIVE_ALARMS"):
        alarm_coverage(alarms[:1], start, now)
