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


# The exact same frozen economic model is used for future fixture sessions.
from copy import deepcopy
from datetime import timedelta
from stocklens import paper as model
from research import sl13_forward_resume_simulation as resume

def continuation_fixture(tmp):
    anchor,_=setup(tmp)
    anchor["state"].update({"version":"0.6","cumulative_fees":21.0,
        "cumulative_slippage_cost":105.0,"cumulative_dividends":0.0,
        "trade_count":12,"last_executed_signal_date":"2026-12-14"})
    scenarios=[]
    for day,prior,weight in [("2026-12-17","2026-12-16",0.0),
                             ("2026-12-18","2026-12-17",0.0),
                             ("2026-12-21","2026-12-18",0.985)]:
        prices={"QQQ":630.0,"TQQQ":44.0}
        market=model.SessionMarket(day,prices.copy(),prices.copy(),prices.copy(),
              {"QQQ":0.0,"TQQQ":0.0},{"QQQ":0.0,"TQQQ":0.0})
        generated=day_clock(prior,21,15)
        scenarios.append({"market":market,"observed_utc":day_clock(day,21,30),
              "signal":{"key":"signals/"+prior+".json","version_id":"fixture-v1",
              "sha256":"a"*64,"saved_utc":generated+timedelta(minutes=1),
              "payload":{"mode":"SHADOW_ONLY_NO_BROKER_ACTIONS",
              "generated_at_utc":generated.isoformat(),
              "execution_plan":{"broker_actions_enabled":False},"action":"NO_CHANGE",
              "latest":{"asof_date":prior,"qqq_weight":weight,"tqqq_weight":0.0,
                        "level":"CASH" if weight==0 else "ONE",
                        "defense_active":False,"target_leverage":weight}}}})
    return anchor,scenarios

def day_clock(day,h,m):
    return datetime.fromisoformat(day+"T"+f"{h:02d}:{m:02d}:00+00:00")

def run_continuation(tmp,anchor,scenarios):
    return resume.simulate(tmp,anchor,preopen_utc=NOW,
                           resume_session="2026-12-17",scenarios=scenarios)

def test_forward_sell_hold_buy_preserves_capital_and_is_deterministic(tmp_path):
    anchor,scenarios=continuation_fixture(tmp_path)
    original=deepcopy(anchor)
    result=run_continuation(tmp_path,anchor,scenarios)
    assert anchor==original
    assert result==run_continuation(tmp_path,anchor,scenarios)
    first,second,third=result["steps"]
    assert {t["side"] for t in first["trades"]}=={"SELL"}
    assert second["trades"]==[]
    assert {t["side"] for t in third["trades"]}=={"BUY"}
    assert first["start_state"]["trade_count"]==12
    assert first["start_state"]["cash"]==1000
    assert first["start_state"]["shares"]=={"QQQ":10,"TQQQ":20}
    assert result["final_state"]["initial_equity"]==10000
    assert result["final_state"]["trade_count"]==12+len(first["trades"])+len(third["trades"])
    assert result["final_state"]["cumulative_fees"]>21
    assert result["recovery_authorized"] is False and result["paper_runtime_qualified"] is False

def test_forward_missing_session_blocks(tmp_path):
    anchor,scenarios=continuation_fixture(tmp_path)
    with pytest.raises(ValueError,match="NONCONSECUTIVE_RESUME_SCENARIOS"):
        run_continuation(tmp_path,anchor,[scenarios[0],scenarios[2]])

def test_forward_late_signal_blocks(tmp_path):
    anchor,scenarios=continuation_fixture(tmp_path)
    scenarios[0]["signal"]["saved_utc"]=day_clock("2026-12-17",14,30)
    with pytest.raises(ValueError,match="SCENARIO_SIGNAL_NOT_PREOPEN"):
        run_continuation(tmp_path,anchor,scenarios)

def test_forward_wrong_lag_blocks(tmp_path):
    anchor,scenarios=continuation_fixture(tmp_path)
    scenarios[1]["signal"]["payload"]["latest"]["asof_date"]="2026-12-16"
    with pytest.raises(ValueError,match="INVALID_LAG1_SCENARIO_SIGNAL"):
        run_continuation(tmp_path,anchor,scenarios)


@pytest.mark.parametrize("change,reason", [
    (dict(cash=9100), "ANCHOR_CASH_EXCEEDS_NAV"),
    (dict(shares={"QQQ":0, "TQQQ":0}), "CASH_ONLY_NAV_MISMATCH"),
    (dict(peak_equity=9500), "INVALID_ANCHOR_PEAK"),
])
def test_inconsistent_anchor(tmp_path, change, reason):
    anchor,_ = setup(tmp_path)
    anchor["state"].update(change)
    with pytest.raises(ValueError, match=reason):
        calculate(tmp_path,anchor)


@pytest.mark.parametrize("field", ["current_paper_nav_verified", "historical_receipts_created",
                                   "broker_orders", "independent_corporate_actions_verified"])
def test_contradictory_flags(tmp_path, field):
    anchor,report = setup(tmp_path)
    report[field] = True
    (tmp_path/"report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="CONFLICTING_REPORT_FLAGS"):
        calculate(tmp_path,anchor)


def test_zero_is_not_attestation(tmp_path):
    anchor,report = setup(tmp_path)
    report["rows"][0]["execution_minute_price_qualified"] = 0
    (tmp_path/"report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="DERIVED_ROWS"):
        calculate(tmp_path,anchor)


@pytest.mark.parametrize("is_report", [True, False])
def test_redirected_archive_file(tmp_path, is_report):
    anchor,report = setup(tmp_path)
    target = tmp_path/("report.json" if is_report else report["sources"][0]["file"])
    copy = tmp_path/"alternate"
    target.rename(copy)
    target.symlink_to(copy)
    with pytest.raises(ValueError, match="UNSAFE_"):
        calculate(tmp_path,anchor)
