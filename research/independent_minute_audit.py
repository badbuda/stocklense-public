"""Offline, read-only comparison of independently supplied Massive minute bars.

No network, AWS, broker or strategy changes. Exact input bytes are hashed;
provider identity is declared, not authenticated by an offline JSON file.
A numerical match is not live execution evidence or independent certification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

SYMBOLS=("QQQ","TQQQ")
KINDS=("prices_0931","prices_0932","closes")
NY=ZoneInfo("America/New_York")
MAX_BYTES=2_000_000
DEFAULT_TOLERANCE_BPS=10.0


def require(condition, message):
    if not condition:
        raise ValueError(message)


def minutes(session):
    cal=xcals.get_calendar("XNYS")
    require(cal.is_session(session),"NON_EXCHANGE_SESSION")
    op=cal.session_open(session).to_pydatetime()
    close=cal.session_close(session).to_pydatetime()
    return op, close, (op+timedelta(minutes=1),op+timedelta(minutes=2),
                      close-timedelta(minutes=1))


def positive(value):
    return type(value) in (int,float) and math.isfinite(value) and value>0


def parse_massive(raw, symbol, session):
    require(symbol in SYMBOLS,"INVALID_SYMBOL")
    require(type(raw) is bytes and 0<len(raw)<=MAX_BYTES,"INVALID_RAW_SIZE")
    doc=json.loads(raw)
    require(type(doc) is dict and doc.get("ticker")==symbol and
            doc.get("status")=="OK" and doc.get("adjusted") is False,
            "INVALID_TICKER_STATUS_OR_ADJUSTMENT")
    require(not doc.get("next_url"),"PAGINATED_RESPONSE_NOT_COMPLETE")
    rows=doc.get("results")
    require(type(rows) is list and bool(rows) and
            type(doc.get("resultsCount")) is int and doc["resultsCount"]==len(rows),
            "INVALID_RESULT_COUNT")
    op,close,required=minutes(session)
    bars={}
    for row in rows:
        require(type(row) is dict,"INVALID_BAR")
        ts=row.get("t")
        require(type(ts) is int and ts>=0 and ts%60000==0,"INVALID_MINUTE_TIMESTAMP")
        when=datetime.fromtimestamp(ts/1000,timezone.utc)
        require(when.astimezone(NY).date().isoformat()==session,"WRONG_BAR_SESSION")
        require(when not in bars,"DUPLICATE_BAR")
        require(positive(row.get("o")) and positive(row.get("c")),"INVALID_BAR_PRICE")
        bars[when]=row
    require(all(t in bars for t in required),"MISSING_EXACT_REQUIRED_MINUTE")
    values={k:bars[t]["c" if k=="closes" else "o"] for k,t in zip(KINDS,required)}
    return {"symbol":symbol,"session":session,"declared_provider":"MASSIVE",
            "raw_sha256":hashlib.sha256(raw).hexdigest(),
            "regular_minutes_observed":sum(op<=t<close for t in bars),
            "regular_minutes_expected":int((close-op).total_seconds()/60),
            "selected_utc":{k:t.isoformat() for k,t in zip(KINDS,required)},
            "prices":values}


def compare(primary, raw_by_symbol, session, *, tolerance_bps=DEFAULT_TOLERANCE_BPS):
    require(type(tolerance_bps) in (int,float) and math.isfinite(tolerance_bps)
            and 0<=tolerance_bps<=100,"INVALID_TOLERANCE")
    require(set(raw_by_symbol)==set(SYMBOLS),"INCOMPLETE_SECOND_SOURCE")
    parsed={s:parse_massive(raw_by_symbol[s],s,session) for s in SYMBOLS}
    comparisons=[]
    for k in KINDS:
        require(type(primary.get(k)) is dict and set(primary[k])==set(SYMBOLS),
                "INCOMPLETE_PRIMARY")
        for s in SYMBOLS:
            a,b=primary[k][s],parsed[s]["prices"][k]
            require(positive(a),"INVALID_PRIMARY_PRICE")
            delta=10000*(b-a)/a
            comparisons.append({"symbol":s,"field":k,"primary":a,"second":b,
                                "delta_bps":delta,
                                "within_tolerance":abs(delta)<=tolerance_bps+1e-10})
    return {"session":session,"comparison_status":
            "NUMERICAL_MATCH_ONLY" if all(x["within_tolerance"] for x in comparisons)
            else "PRICE_DISAGREEMENT_REVIEW_REQUIRED",
            "tolerance_bps":tolerance_bps,"comparisons":comparisons,
            "second_source":parsed,"source_identity_authenticated":False,
            "independent_vendor_verified":False,"broker_fill_verified":False,
            "production_promotion":False}


def dec07_audit(raw_by_symbol, *, tolerance_bps=DEFAULT_TOLERANCE_BPS):
    """Use immutable Yahoo refetch fixture; compare disputed original fill separately."""
    from research.dec07_quote_replay import ROOT, DAY, replay
    sources=json.loads((ROOT/"input.json").read_text())["sources"]
    baseline=replay(sources)
    values={s:next(x["bars_utc"] for x in sources if x["symbol"]==s) for s in SYMBOLS}
    primary={k:{s:values[s][DAY+"T"+t] for s in SYMBOLS}
             for k,t in zip(KINDS,("14:31","14:32","20:59"))}
    result=compare(primary,raw_by_symbol,DAY,tolerance_bps=tolerance_bps)
    # Receipt price is from the preserved trade export, not a second vendor.
    disputed=next(d for d in baseline["differences"] if d[:2]==["TQQQ","09:32"])
    original=disputed[2]
    refetch=disputed[3]
    second=result["second_source"]["TQQQ"]["prices"]["prices_0932"]
    result["disputed_trade"]={"receipt":original,"yahoo_refetch":refetch,
                              "second":second,
                              "delta_to_receipt_bps":10000*(second-original)/original,
                              "delta_to_refetch_bps":10000*(second-refetch)/refetch,
                              "causal_attribution":"NOT_PROVEN"}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qqq",required=True,type=Path)
    parser.add_argument("--tqqq",required=True,type=Path)
    args=parser.parse_args()
    result=dec07_audit({"QQQ":args.qqq.read_bytes(),"TQQQ":args.tqqq.read_bytes()})
    print(json.dumps(result,indent=2,allow_nan=False))
    return 0 if result["comparison_status"]=="NUMERICAL_MATCH_ONLY" else 2


if __name__=="__main__":
    raise SystemExit(main())
