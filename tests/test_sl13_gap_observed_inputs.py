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


@pytest.mark.parametrize("raw,reason", [
    (b'{"close":12,"close":13}', "DUPLICATE_JSON_FIELD"),
    (b'{"open":NaN}', "INVALID_JSON_CONSTANT"),
])
def test_strict_json(raw, reason):
    with pytest.raises(ValueError, match=reason):
        a.decode(raw)


@pytest.mark.parametrize("value", ["6,30", "6$30"])
def test_malformed_price(value):
    with pytest.raises(ValueError, match="INVALID_NUMERIC"):
        a.number(value)
    assert a.number("$1,230.00") == 1230


@pytest.mark.parametrize("case,reason", [
    ("currency","NON_USD_QUOTE"), ("type","NOT_ETF"),
    ("premarket","NOT_REGULAR_OPEN"), ("truncated","NASDAQ_TRUNCATED"),
    ("precision","NASDAQ_SUBCENT"), ("split","SPLIT_RATIO_CONFLICT"),
    ("foreign","NON_USD_DISTRIBUTION"), ("unknown","UNSUPPORTED_SYMBOL"),
])
def test_vendor_contract(case, reason):
    symbol = "SPY" if case == "unknown" else "QQQ"
    y,n = fixture(symbol)
    bar = y["chart"]["result"][0]
    if case == "currency": bar["meta"]["currency"] = "EUR"
    if case == "type": bar["meta"]["instrumentType"] = "OPTION"
    if case == "premarket": bar["timestamp"] = [STAMP-3600]
    if case == "truncated": n["data"]["totalRecords"] = "2"
    if case == "precision": n["data"]["tradesTable"]["rows"][0]["close"] = "630.001"
    if case == "split":
        bar["events"] = {"splits":{"a":dict(date=STAMP,numerator=2,denominator=1,splitRatio="1:2")}}
    if case == "foreign":
        bar["events"] = {"dividends":{"a":dict(date=STAMP,amount=1,currency="EUR")}}
    with pytest.raises(ValueError, match=reason):
        a.verify(symbol,DAY,y,n)


def test_stop_after_two_timeouts_per_source(tmp_path):
    calls = []
    def fetch(url):
        calls.append(url)
        raise TimeoutError()
    r = a.run(tmp_path, now=datetime(2026,12,18,22,tzinfo=timezone.utc), retrieve=fetch)
    assert len(calls) == 4 and len(r["errors"]) == 12
    assert r["errors"][-1]["error"] == "SKIPPED_AFTER_REPEATED_TIMEOUT"
    assert r["status"] == "GAP_INPUTS_BLOCKED"


def test_client_preserves_raw_response():
    from types import SimpleNamespace
    body = b'{"chart":  {}}'
    client = SimpleNamespace(get=lambda **kw: SimpleNamespace(status_code=200, content=body))
    assert a.client_fetch(a.urls("QQQ",DAY)["yahoo"], client=client) == body


def test_client_limit_stops_later_calls(tmp_path, monkeypatch):
    from types import SimpleNamespace
    calls = []
    class YFRateLimitError(Exception): pass
    def get(**kw):
        calls.append(kw)
        raise YFRateLimitError()
    monkeypatch.setattr(a, "fetch", lambda url: b'{}')
    def retrieve(url):
        return a.client_fetch(url,client=SimpleNamespace(get=get))
    out = a.run(tmp_path, now=datetime(2026,12,18,22,tzinfo=timezone.utc), retrieve=retrieve)
    assert len(calls)==1 and out["status"]=="GAP_INPUTS_BLOCKED"
    assert sum(e["error"]=="SKIPPED_AFTER_HTTP_429" for e in out["errors"])==5


def test_browser_challenge_stops_supplemental(tmp_path):
    result = a.supplemental(tmp_path,[DAY],lambda url:b"<!DOCTYPE html><html>")
    assert len(result)==1 and result[0]["detail"]=="HTML_NOT_CSV"
    assert not list(tmp_path.glob("*.csv"))


@pytest.mark.parametrize("offset", [0, 1, 60, -1, 61])
def test_daily_closing_stamp(offset):
    y,n = fixture()
    bar = y["chart"]["result"][0]
    close = STAMP+390*60
    bar["timestamp"] = [close+offset]
    bar["meta"].update(regularMarketTime=close+offset, regularMarketPrice=630,
        dataGranularity="1d", currentTradingPeriod={"regular":{"start":STAMP, "end":close}})
    if 0 <= offset <= 60:
        assert a.verify("QQQ",DAY,y,n)["nasdaq_close"] == "630.00"
        bar["meta"]["regularMarketPrice"] = 629
        with pytest.raises(ValueError, match="CLOSE_PRINT_MISMATCH"):
            a.verify("QQQ",DAY,y,n)
    else:
        with pytest.raises(ValueError, match="NOT_REGULAR_OPEN_OR_CLOSE"):
            a.verify("QQQ",DAY,y,n)


def test_single_source_is_never_a_cross_check(tmp_path):
    def fetch(url):
        if "nasdaq" in url:
            raise TimeoutError()
        return json.dumps(fixture("TQQQ" if "TQQQ" in url else "QQQ")[0]).encode()
    r = a.run(tmp_path, now=datetime(2026,12,17,12,tzinfo=timezone.utc), retrieve=fetch)
    assert len(r["single_source_only"]) == 2 and r["rows"] == []
    assert not any(x["eligible_for_accounting"] for x in r["single_source_only"])
    assert r["status"] == "GAP_INPUTS_BLOCKED" and not r["recovery_authorized"]


@pytest.mark.parametrize("problem", ["duplicate","symbol","missing","invalid","reference"])
def test_independent_evidence_rejects(problem):
    row = dict(date=DAY,low=620,close=630,high=640)
    doc = dict(symbol="QQQ", data=[row])
    prices = {("QQQ",DAY): "630.00"}
    if problem=="duplicate": doc["data"].append(row)
    if problem=="symbol": doc["symbol"]="TQQQ"
    if problem=="missing": row["date"]="2026-12-15"
    if problem=="invalid": row["close"]=650
    if problem=="reference": prices.clear()
    with pytest.raises(ValueError):
        a.exchange_check(json.dumps(doc).encode(),"QQQ",[DAY],prices)


@pytest.mark.parametrize("missing,close,blocked",[(True,630,True),(False,630,False),(False,629,True)])
def test_exchange_cannot_override_missing_or_conflicting_inputs(tmp_path,missing,close,blocked):
    def symbol(url):
        return "TQQQ" if "TQQQ" in url else "QQQ"
    def fetch(url):
        if missing and "nasdaq" in url:
            raise TimeoutError()
        return json.dumps(fixture(symbol(url))[int("nasdaq" in url)]).encode()
    def exchange(url):
        return json.dumps(dict(symbol=symbol(url), data=[
            dict(date=DAY,low=620,high=640,close=close)])).encode()
    report = a.run(tmp_path, now=datetime(2026,12,17,12,tzinfo=timezone.utc),
                   retrieve=fetch, exchange=exchange)
    assert (report["status"]=="GAP_INPUTS_BLOCKED") is blocked
    assert len(report["exchange_diagnostic"])==2
    assert all(r["matched"] == (close==630) for r in report["exchange_diagnostic"])
    assert report["recovery_authorized"] is False
