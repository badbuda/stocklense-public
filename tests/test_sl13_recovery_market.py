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
