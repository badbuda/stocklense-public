from datetime import datetime, timezone
import json
import pytest
from research import sl13_gap_observed_inputs as a

DAY = "2026-12-16"
STAMP = int(datetime(2026,12,16,14,30,tzinfo=timezone.utc).timestamp())

def fixture(symbol="QQQ"):
    return {"chart":{"error":None,"result":[{"meta":{"symbol":symbol,
        "exchangeTimezoneName":"America/New_York"},"timestamp":[STAMP],
        "indicators":{"quote":[{"close":[630.000002]}]}}]}}, {
        "status":{"rCode":200},"data":{"symbol":symbol,
        "tradesTable":{"rows":[{"date":"12/16/2026","close":"630.00"}]}}}

def test_two_closes_no_actions_not_independently_verified():
    y,n=fixture()
    result=a.verify("QQQ",DAY,y,n)
    assert result["nasdaq_close"]=="630.00"
    assert result["corporate_actions_yahoo_reported"]=={}
    assert result["corporate_action_independent_verification"] is False

def test_action_explicitly_retained():
    y,n=fixture()
    y["chart"]["result"][0]["events"]={"dividends":{"a":{"date":STAMP,"amount":1.25}}}
    assert a.verify("QQQ",DAY,y,n)["corporate_actions_yahoo_reported"]=={"dividends":"1.25"}

@pytest.mark.parametrize("problem,reason",[
    ("missing_close","INVALID_NUMERIC_FIELD"),("wrong_day","YAHOO_SINGLE_SESSION_MISMATCH"),
    ("wrong_symbol","NASDAQ_SYMBOL_MISMATCH"),("conflict","DAILY_CLOSE_PROVIDER_MISMATCH"),
    ("capital_gain","CAPITAL_GAINS_DISTRIBUTION_REQUIRES_ACCOUNTING_REVIEW")])
def test_bad_inputs_block(problem,reason):
    y,n=fixture()
    r=y["chart"]["result"][0]
    if problem=="missing_close": r["indicators"]["quote"][0]["close"]=[None]
    if problem=="wrong_day": r["timestamp"]=[STAMP-86400]
    if problem=="wrong_symbol": n["data"]["symbol"]="TQQQ"
    if problem=="conflict": n["data"]["tradesTable"]["rows"][0]["close"]="631"
    if problem=="capital_gain": r["events"]={"capitalGains":{"a":{"date":STAMP,"amount":1}}}
    with pytest.raises(ValueError,match=reason): a.verify("QQQ",DAY,y,n)

def test_only_completed_days_and_archive_raw(tmp_path):
    def fetch(url):
        y,n=fixture("TQQQ" if "TQQQ" in url else "QQQ")
        return json.dumps(y if "yahoo.com" in url else n).encode()
    report=a.run(tmp_path,now=datetime(2026,12,17,18,tzinfo=timezone.utc),retrieve=fetch)
    assert report["completed_gap_sessions"]==[DAY]
    assert len(report["rows"])==2
    assert len(report["sources"])==4
    assert report["recovery_authorized"] is False
    assert (tmp_path/"report.json").exists()

def test_network_failure_is_not_zero_return(tmp_path):
    def fetch(url): raise OSError("unavailable")
    report=a.run(tmp_path,now=datetime(2026,12,17,18,tzinfo=timezone.utc),retrieve=fetch)
    assert report["status"]=="GAP_INPUTS_BLOCKED"
    assert len(report["errors"])==4
    assert report["rows"]==[]


HEADER = b"Date,Open,High,Low,Close,Volume\n"
BAR = b"2026-12-16,620,640,615,630,1000\n"


@pytest.mark.parametrize("raw", [HEADER, b"No data", HEADER+BAR+BAR,
    HEADER+BAR.replace(b"16,", b"15,"), HEADER+BAR.replace(b"640", b"610"),
    HEADER+BAR.replace(b"630", b"NaN"), HEADER+BAR.replace(b"1000", b"0")])
def test_reject_wrong_csv(raw):
    with pytest.raises(ValueError):
        a.csv_observations(raw, [DAY])


def test_csv_does_not_unlock_and_rate_limit_is_per_vendor(tmp_path):
    from urllib.error import HTTPError
    calls = []
    def fetch(url):
        calls.append(url)
        if "yahoo.com" in url:
            raise HTTPError(url, 429, "limited", {}, None)
        raise TimeoutError()
    r = a.run(tmp_path, now=datetime(2026,12,17,18,tzinfo=timezone.utc),
              retrieve=fetch, diagnostic_fetch=lambda url: HEADER+BAR)
    assert len(calls) == 3
    assert r["errors"][2]["error"] == "SKIPPED_AFTER_HTTP_429"
    assert r["status"] == "GAP_INPUTS_BLOCKED" and not r["rows"]
    assert len(r["supplemental_only"]) == 2
    for item in r["supplemental_only"]:
        assert item["closes"] == {DAY:"630"}
        assert not item["eligible_for_accounting"]
        assert (tmp_path / item["file"]).read_bytes() == HEADER+BAR
