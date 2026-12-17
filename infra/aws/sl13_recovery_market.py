"""Recovery-only strict daily corporate-action confirmation.

The original frozen model is not changed. Its minute-data acquisition is
reused, then each daily source row must independently be present in a
second request to the SAME provider. Empty daily data cannot mean zero
dividends/splits. This is not independent-vendor corroboration.
"""
from datetime import date, timedelta
import math

from stocklens import paper as model


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def strict_fetch(prior,day,*,minute_fetch=None,daily_fetch=None):
    market=(minute_fetch or model.fetch_execution_market)(prior,day)
    need(market.session_date==day,"RECOVERY_MARKET_WRONG_DAY")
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
        idx=frame.index[0]
        need(getattr(idx,"tzinfo",None) is not None
             and idx.tz_convert("America/New_York").date().isoformat()==day,
             "RECOVERY_DAILY_ACTION_DATE:"+symbol)
        row=frame.iloc[0]
        close,div,split=(float(row[k]) for k in ("Close","Dividends","Stock Splits"))
        need(all(math.isfinite(v) for v in (close,div,split))
             and close>0 and div>=0 and split>=0,"RECOVERY_DAILY_ACTION_VALUES:"+symbol)
        need(abs(close-market.closes[symbol])<=0.01,
             "RECOVERY_DAILY_MINUTE_CLOSE_DISAGREEMENT:"+symbol)
        need(abs(div-market.dividends[symbol])<=1e-8 and
             abs(split-market.split_ratios[symbol])<=1e-8,
             "RECOVERY_DAILY_ACTION_DISAGREEMENT:"+symbol)
        need(split==0,"RECOVERY_SPLIT_REVIEW_REQUIRED")
    return market
