"""Synthetic parser fixtures only; no actual second vendor prices are claimed."""
import json
from datetime import datetime,timezone
import pytest
from research.independent_minute_audit import compare,dec07_audit,parse_massive,minutes

DAY="2026-12-07"


def raw(symbol,session=DAY,prices=(100.,101.,102.),mutate=None):
    _,_,times=minutes(session)
    rows=[{"t":int(t.timestamp()*1000),"o":p,"c":p} for t,p in zip(times,prices)]
    doc={"ticker":symbol,"status":"OK","adjusted":False,"resultsCount":len(rows),"results":rows}
    if mutate: mutate(doc)
    return json.dumps(doc).encode()


def primary():
    return {k:{"QQQ":v,"TQQQ":v} for k,v in zip(
        ("prices_0931","prices_0932","closes"),(100.,101.,102.))}


def test_match_does_not_qualify_vendor():
    r=compare(primary(),{s:raw(s) for s in ("QQQ","TQQQ")},DAY)
    assert r["comparison_status"]=="NUMERICAL_MATCH_ONLY"
    assert r["independent_vendor_verified"] is False
    assert r["source_identity_authenticated"] is False
    assert len(r["comparisons"])==6
    assert r["second_source"]["QQQ"]["regular_minutes_observed"]==3
    assert r["second_source"]["QQQ"]["regular_minutes_expected"]==390


def test_conflict_detected():
    r=compare(primary(),{"QQQ":raw("QQQ"),"TQQQ":raw("TQQQ",prices=(100,102,102))},DAY)
    assert r["comparison_status"]=="PRICE_DISAGREEMENT_REVIEW_REQUIRED"
    assert [x["field"] for x in r["comparisons"] if not x["within_tolerance"]]==["prices_0932"]


def test_half_day_uses_exchange_close_and_bar_close_not_open():
    day="2026-11-27"
    def mutate(d): d["results"][-1]["o"]=999
    p=parse_massive(raw("QQQ",day,mutate=mutate),"QQQ",day)
    assert p["selected_utc"]["closes"]==day+"T17:59:00+00:00"
    assert p["regular_minutes_expected"]==210
    assert p["prices"]["closes"]==102


def test_summer_dst():
    p=parse_massive(raw("QQQ","2026-07-10"),"QQQ","2026-07-10")
    assert p["selected_utc"]["prices_0931"]=="2026-07-10T13:31:00+00:00"


@pytest.mark.parametrize("mutate,error",[
    (lambda d:d.update(adjusted=True),"INVALID_TICKER_STATUS_OR_ADJUSTMENT"),
    (lambda d:d.update(ticker="SPY"),"INVALID_TICKER_STATUS_OR_ADJUSTMENT"),
    (lambda d:d.update(status="ERROR"),"INVALID_TICKER_STATUS_OR_ADJUSTMENT"),
    (lambda d:d.update(next_url="page2"),"PAGINATED_RESPONSE"),
    (lambda d:d.update(resultsCount=4),"INVALID_RESULT_COUNT"),
    (lambda d:d["results"][1].update(t=d["results"][0]["t"]),"DUPLICATE_BAR"),
    (lambda d:d["results"][1].update(t=d["results"][1]["t"]+1),"INVALID_MINUTE_TIMESTAMP"),
    (lambda d:d["results"][1].update(t=d["results"][1]["t"]-86400000),"WRONG_BAR_SESSION"),
    (lambda d:d["results"][1].update(t=d["results"][1]["t"]+60000),"MISSING_EXACT_REQUIRED_MINUTE"),
    (lambda d:d["results"][1].update(o=0),"INVALID_BAR_PRICE"),
    (lambda d:d["results"][1].update(c=float("nan")),"INVALID_BAR_PRICE"),
])
def test_invalid_bars(mutate,error):
    with pytest.raises(ValueError,match=error):
        parse_massive(raw("QQQ",mutate=mutate),"QQQ",DAY)


def test_missing_symbol_rejected():
    with pytest.raises(ValueError,match="INCOMPLETE_SECOND_SOURCE"):
        compare(primary(),{"QQQ":raw("QQQ")},DAY)


def test_dec07_original_and_refetch_never_conflated():
    r=dec07_audit({"QQQ":raw("QQQ",prices=(644.3300170898438,642.52001953125,644.0800170898438)),
                   "TQQQ":raw("TQQQ",prices=(47.04999923706055,46.935001373291016,46.97999954223633))})
    d=r["disputed_trade"]
    assert d["receipt"]==46.654998779296875
    assert d["delta_to_refetch_bps"]==0
    assert d["delta_to_receipt_bps"]==pytest.approx(60.01449,rel=.0001)
    assert d["causal_attribution"]=="NOT_PROVEN"
    assert r["independent_vendor_verified"] is False
