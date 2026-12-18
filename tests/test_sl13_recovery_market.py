import pandas as pd
import pytest
from stocklens import paper as model
from infra.aws import sl13_recovery_market as r

DAY="2026-12-18"
PRIOR="2026-12-17"
def market(*args):
    p={"QQQ":630.0,"TQQQ":44.0}
    return model.SessionMarket(DAY,p.copy(),p.copy(),p.copy(),
        {"QQQ":0.0,"TQQQ":0.0},{"QQQ":0.0,"TQQQ":0.0})
def daily(symbol):
    return pd.DataFrame({"Close":[630.0 if symbol=="QQQ" else 44.0],
        "Dividends":[0.0],"Stock Splits":[0.0]},
        index=pd.DatetimeIndex([DAY],tz="America/New_York"))
def test_strict_daily_confirmation():
    assert r.strict_fetch(PRIOR,DAY,minute_fetch=market,daily_fetch=daily)==market()
@pytest.mark.parametrize("mutation,reason",[
    (lambda f:f.iloc[:0],"DAILY_ACTION_ROW_MISSING"),
    (lambda f:f.drop(columns="Dividends"),"DAILY_ACTION_ROW_MISSING"),
    (lambda f:f.tz_localize(None),"DAILY_ACTION_DATE"),
    (lambda f:f.set_axis(pd.DatetimeIndex([PRIOR],tz="America/New_York")),"DAILY_ACTION_DATE"),
    (lambda f:f.assign(Dividends=float("nan")),"DAILY_ACTION_VALUES"),
    (lambda f:f.assign(Close=f.Close+0.1),"DAILY_MINUTE_CLOSE_DISAGREEMENT"),
    (lambda f:f.assign(Dividends=0.1),"DAILY_ACTION_DISAGREEMENT"),
    (lambda f:f.assign(**{"Stock Splits":2.0}),"DAILY_ACTION_DISAGREEMENT"),
])
def test_missing_or_disagreeing_daily_data_blocks(mutation,reason):
    with pytest.raises(ValueError,match=reason):
        r.strict_fetch(PRIOR,DAY,minute_fetch=market,daily_fetch=lambda s:mutation(daily(s)))


def test_prior_must_be_adjacent():
    with pytest.raises(ValueError, match="NONCONSECUTIVE"):
        r.strict_fetch("2026-12-16", DAY, minute_fetch=market, daily_fetch=daily)


@pytest.mark.parametrize("field,value,reason", [
    ("prices_0931", 0, "INVALID_MARKET"),
    ("prices_0932", float("inf"), "INVALID_MARKET"),
    ("closes", True, "INVALID_MARKET"),
    ("dividends", -1e-10, "INVALID_MARKET"),
    ("split_ratios", 1e-10, "SPLIT_REVIEW"),
])
def test_minute_values(field, value, reason):
    m = market()
    getattr(m, field)["QQQ"] = value
    with pytest.raises(ValueError, match=reason):
        r.strict_fetch(PRIOR, DAY, minute_fetch=lambda *_: m, daily_fetch=daily)


def test_extra_asset():
    m = market()
    m.closes["SPY"] = 100
    with pytest.raises(ValueError, match="SYMBOL_SET"):
        r.strict_fetch(PRIOR, DAY, minute_fetch=lambda *_: m, daily_fetch=daily)


def test_unqualified_source():
    from dataclasses import replace
    m = replace(market(), source="DAILY_ADJUSTED")
    with pytest.raises(ValueError, match="WRONG_SOURCE"):
        r.strict_fetch(PRIOR, DAY, minute_fetch=lambda *_: m, daily_fetch=daily)


@pytest.mark.parametrize("change,reason", [
    (lambda f: f.assign(**{"Capital Gains": 1.2}), "CAPITAL_GAINS"),
    (lambda f: f.assign(Dividends=False), "DAILY_ACTION_VALUES"),
    (lambda f: pd.concat([f, f[["Close"]]], axis=1), "DUPLICATE_COLUMN"),
])
def test_ambiguous_daily(change, reason):
    with pytest.raises(ValueError, match=reason):
        r.strict_fetch(PRIOR, DAY, minute_fetch=market, daily_fetch=lambda s: change(daily(s)))


def test_exact_cent_tolerance():
    m = market()
    m.closes["TQQQ"] = 44.01
    assert r.strict_fetch(PRIOR, DAY, minute_fetch=lambda *_: m, daily_fetch=daily) == m
