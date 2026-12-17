from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json

import pytest
from research import sl13_gap_observed_inputs as obs
from research import sl13_gap_close_valuation as v

DAY="2026-12-16"
NOW=datetime(2026,12,17,12,tzinfo=timezone.utc)
STAMP=int(datetime(2026,12,16,14,30,tzinfo=timezone.utc).timestamp())


def setup(tmp, *, split=False):
    rows, sources=[], []
    for symbol in obs.SYMBOLS:
        close=630 if symbol=="QQQ" else 44
        data={"meta":{"symbol":symbol,"exchangeTimezoneName":"America/New_York"},
              "timestamp":[STAMP],"indicators":{"quote":[{"close":[close]}]}}
        if split and symbol=="QQQ":
            data["events"]={"splits":{"a":{"date":STAMP,"numerator":2,"denominator":1}}}
        y={"chart":{"error":None,"result":[data]}}
        n={"status":{"rCode":200},"data":{"symbol":symbol,
            "tradesTable":{"rows":[{"date":"12/16/2026","close":str(close)}]}}}
        rows.append(obs.verify(symbol,DAY,y,n))
        for vendor,obj in (("yahoo",y),("nasdaq",n)):
            name=f"{DAY}_{symbol}_{vendor}.json"
            raw=json.dumps(obj).encode()
            (tmp/name).write_bytes(raw)
            sources.append({"file":name,"url":obs.urls(symbol,DAY)[vendor],
                            "sha256":hashlib.sha256(raw).hexdigest(),
                            "retrieved_utc":"2026-12-17T10:01:00+00:00"})
    report={"status":"DAILY_CLOSES_CROSS_CHECKED_ACTIONS_SINGLE_VENDOR","errors":[],
            "recovery_authorized":False,"completed_gap_sessions":[DAY],
            "checked_utc":"2026-12-17T10:00:00+00:00","anchor_session":obs.ANCHOR,
            "sources":sources,"rows":rows}
    (tmp/"report.json").write_text(json.dumps(report))
    anchor={"status":"VERIFIED_LAST_STATE_GAP_STILL_BLOCKED","recovery_executed":False,
            "last_verified_session":obs.ANCHOR,
            "state":{"last_mark_session":obs.ANCHOR,"shares":{"QQQ":10,"TQQQ":20},
                     "cash":1000,"initial_equity":10000,"peak_equity":11000,"last_equity":9000}}
    return anchor,report


def calculate(tmp,anchor,now=NOW):
    return v.value_gap(tmp,anchor,now=now,resume_session="2026-12-17")


def test_exact_daily_hold_without_minute_fabrication(tmp_path):
    anchor,_=setup(tmp_path)
    out=calculate(tmp_path,anchor)
    assert Decimal(out["projected_nav_usd"])==8180
    assert out["shares"]==anchor["state"]["shares"]
    assert out["historical_receipts_created"] is False
    assert out["recovery_authorized"] is False
    assert out["current_paper_nav_verified"] is False
    assert out["anchor_aws_reverified_in_this_function"] is False


def test_modified_raw_bytes_block(tmp_path):
    anchor,report=setup(tmp_path)
    (tmp_path/report["sources"][0]["file"]).write_text("{}")
    with pytest.raises(ValueError,match="RAW_SOURCE_HASH_MISMATCH"):
        calculate(tmp_path,anchor)


def test_forged_derived_row_blocks(tmp_path):
    anchor,report=setup(tmp_path)
    report["rows"][0]["nasdaq_close"]="999"
    (tmp_path/"report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError,match="DERIVED_ROWS_DO_NOT_MATCH_RAW"):
        calculate(tmp_path,anchor)


def test_missing_source_blocks(tmp_path):
    anchor,report=setup(tmp_path)
    report["sources"].pop()
    (tmp_path/"report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError,match="RAW_SOURCE_COVERAGE_MISMATCH"):
        calculate(tmp_path,anchor)


def test_split_not_silently_double_adjusted(tmp_path):
    anchor,_=setup(tmp_path,split=True)
    with pytest.raises(ValueError,match="SPLIT_PRICE_CONVENTION_REQUIRES_REVIEW"):
        calculate(tmp_path,anchor)


def test_post_open_blocks(tmp_path):
    anchor,_=setup(tmp_path)
    with pytest.raises(ValueError,match="RESUME_OPEN_PASSED"):
        calculate(tmp_path,anchor,datetime(2026,12,17,14,30,tzinfo=timezone.utc))
