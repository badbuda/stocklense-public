"""Recovery-only strict daily corporate-action confirmation.

The original frozen model is not changed. Its minute-data acquisition is
reused, then each daily source row must independently be present in a
second request to the SAME provider. Empty daily data cannot mean zero
dividends/splits. This is not independent-vendor corroboration.
"""
from datetime import date, timedelta
import math
from decimal import Decimal
from numbers import Real
import exchange_calendars as xcals

from stocklens import paper as model


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def strict_fetch(prior,day,*,minute_fetch=None,daily_fetch=None):
    cal = xcals.get_calendar("XNYS")
    need(cal.is_session(day) and cal.previous_session(day).date().isoformat() == prior,
         "RECOVERY_NONCONSECUTIVE_SESSION")
    market=(minute_fetch or model.fetch_execution_market)(prior,day)
    need(market.session_date==day,"RECOVERY_MARKET_WRONG_DAY")
    need(market.source == "YFINANCE_1M_RAW", "RECOVERY_WRONG_SOURCE")
    for field in ("prices_0931", "prices_0932", "closes", "dividends", "split_ratios"):
        values = getattr(market, field)
        need(set(values) == set(model.SYMBOLS), "RECOVERY_SYMBOL_SET:"+field)
        for value in values.values():
            need(isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)
                 and (value >= 0 if field in ("dividends", "split_ratios") else value > 0),
                 "RECOVERY_INVALID_MARKET:"+field)
    if daily_fetch is None:
        import yfinance as yf
        def daily_fetch(symbol):
            return yf.Ticker(symbol).history(start=day,
                end=(date.fromisoformat(day)+timedelta(days=1)).isoformat(),
                interval="1d",auto_adjust=False,actions=True,prepost=False)
    for symbol in model.SYMBOLS:
        frame=daily_fetch(symbol)
        need(frame is not None and len(frame)==1
             and {"Close","Dividends","Stock Splits"}<=set(frame.columns),
             "RECOVERY_DAILY_ACTION_ROW_MISSING:"+symbol)
        need(frame.columns.is_unique, "RECOVERY_DUPLICATE_COLUMN")
        idx=frame.index[0]
        need(getattr(idx,"tzinfo",None) is not None
             and idx.tz_convert("America/New_York").date().isoformat()==day,
             "RECOVERY_DAILY_ACTION_DATE:"+symbol)
        row=frame.iloc[0]
        for field in ("Close", "Dividends", "Stock Splits", "Capital Gains"):
            if field in frame.columns:
                value = frame[field].iloc[0]
                need(isinstance(value, Real) and not isinstance(value, bool)
                     and math.isfinite(value), "RECOVERY_DAILY_ACTION_VALUES:"+symbol)
                if field == "Capital Gains":
                    need(value == 0, "RECOVERY_CAPITAL_GAINS_REVIEW")
        close,div,split=(float(row[k]) for k in ("Close","Dividends","Stock Splits"))
        need(all(math.isfinite(v) for v in (close,div,split))
             and close>0 and div>=0 and split>=0,"RECOVERY_DAILY_ACTION_VALUES:"+symbol)
        need(abs(Decimal(str(close))-Decimal(str(market.closes[symbol])))<=Decimal("0.01"),
             "RECOVERY_DAILY_MINUTE_CLOSE_DISAGREEMENT:"+symbol)
        need(abs(div-market.dividends[symbol])<=1e-8 and
             abs(split-market.split_ratios[symbol])<=1e-8,
             "RECOVERY_DAILY_ACTION_DISAGREEMENT:"+symbol)
        need(split==0 and market.split_ratios[symbol]==0,"RECOVERY_SPLIT_REVIEW_REQUIRED")
    return market
