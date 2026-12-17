"""Integrated in-memory versioned S3, actual model accounting, no AWS/vendor calls."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import pytest

from infra.aws import sl13_recovery_segment as r
from stocklens import paper as model

RESUME="2026-12-18"
DAYS=("2026-12-18","2026-12-21","2026-12-22")
GAP=("2026-12-16","2026-12-17")


def clock(day,h=21,m=30):
    return datetime.fromisoformat(f"{day}T{h:02d}:{m:02d}:00+00:00")


class StorageError(RuntimeError):
    def __init__(self,code):
        super().__init__(code)
        self.response={"Error":{"Code":code}}


class S3:
    def __init__(self):
        self.objects={}
        self.now=clock(RESUME)
        self.fail_key=None
        self.writes=[]
    def seed(self,k,p,when=None):
        raw=r.canonical(p)
        v=f"v{len(self.objects)+1}"
        self.objects[k]={"raw":raw,"v":v,"time":when or self.now}
        return v
    def list_object_versions(self,*,Bucket,Prefix,MaxKeys):
        assert Bucket==r.proof.BUCKET
        return {"IsTruncated":False,"Versions":[{"Key":k,"VersionId":v["v"],"IsLatest":True}
                 for k,v in self.objects.items() if k.startswith(Prefix)]}
    def head_object(self,*,Bucket,Key,VersionId=None):
        assert Bucket==r.proof.BUCKET
        if Key not in self.objects: raise StorageError("404")
        obj=self.objects[Key]
        assert VersionId is None or VersionId==obj["v"]
        return {"VersionId":obj["v"],"ContentLength":len(obj["raw"]),"LastModified":obj["time"],
                "Metadata":{"sha256":r.digest(obj["raw"])}}
    def get_object(self,*,Bucket,Key,VersionId):
        assert Bucket==r.proof.BUCKET
        obj=self.objects[Key]
        assert VersionId==obj["v"]
        return {"VersionId":obj["v"],"Body":io.BytesIO(obj["raw"])}
    def put_object(self,*,Bucket,Key,Body,IfNoneMatch,ContentType,Metadata):
        assert Bucket==r.proof.BUCKET and IfNoneMatch=="*"
        assert Metadata["sha256"]==r.digest(Body)
        if Key==self.fail_key:
            self.fail_key=None
            raise StorageError("500")
        if Key in self.objects: raise StorageError("412")
        self.writes.append(Key)
        return {"VersionId":self.seed(Key,json.loads(Body))}


def fixture():
    s3=S3()
    st=model.new_state()
    st.update({"cash":1617.5747229124154,"shares":{"QQQ":135,"TQQQ":265},
               "last_mark_session":r.proof.PRIOR,"last_executed_signal_date":"2026-12-14",
               "last_equity":97541.9787527586,"peak_equity":106498.56954511498,
               "cumulative_fees":21.118155803117368,"cumulative_slippage_cost":105.4925232009707,
               "trade_count":12})
    pk=r.proof.PREFIX+"sessions/"+r.proof.PRIOR+".json"
    ck=r.proof.PREFIX+"continuity/"+r.proof.PRIOR+".json"
    pv=s3.seed(pk,{"book":r.proof.BOOK,"session":r.proof.PRIOR,
                  "broker_orders_authorized":False,"broker_fills_observed":False,"state":st},
                  clock(r.proof.PRIOR))
    s3.seed(ck,{"book":r.proof.BOOK,"session":r.proof.PRIOR,"broker_orders":False,
              "broker_fills":False,"status":"MODELLED_RECEIPT_NOT_INDEPENDENTLY_QUALIFIED",
              "evidence":{"paper_key":pk,"paper_version_id":pv,
                          "paper_sha256":r.digest(s3.objects[pk]["raw"])}},clock(r.proof.PRIOR))
    anchor=r.proof.gap_anchor(s3)
    for prior,day,w in zip(("2026-12-17","2026-12-18","2026-12-21"),DAYS,(0,0,0.985)):
        when=clock(day,5,30)
        s3.seed("signals/"+prior+".json",{"mode":r.MODE,"generated_at_utc":(when-timedelta(minutes=1)).isoformat(),
                "execution_plan":{"broker_actions_enabled":False},"action":"NO_CHANGE",
                "latest":{"asof_date":prior,"qqq_weight":w,"tqqq_weight":0.0,"level":0 if not w else 1,
                          "target_leverage":w,"defense_active":False}},when)
    sig=r.adapter._verified(s3,"signals/2026-12-17.json")
    # Explicit injected close evidence, NOT actual market observations.
    marks=[]
    for d in GAP:
        nav=st["cash"]+135*630+265*44
        marks.append({"session":d,"nav_usd":str(nav),"cash_usd":str(st["cash"]),
                      "dividend_credit_usd_single_vendor":"0","close_usd":{"QQQ":"630","TQQQ":"44"}})
    c={"schema":"stocklens-forward-gap-recovery-candidate-v1","book":r.proof.BOOK,
       "resume_session":RESUME,"checked_utc":clock(RESUME,10,0).isoformat(),
       "anchor_session":r.proof.PRIOR,"recovery_authorized":False,"broker_orders":False,
       **{k:anchor[k] for k in ("anchor_paper_version","anchor_paper_sha256","anchor_continuity_version","anchor_continuity_sha256")},
       "missing_sessions":list(GAP),"next_signal_key":sig["key"],
       "next_signal_version":sig["version_id"],"next_signal_sha256":sig["sha256"],
       "projection":{"status":"HYPOTHETICAL_DAILY_CLOSE_VALUATION_NOT_RECOVERY",
           "shares":st["shares"],"recovery_authorized":False,"gap_rows":marks,
           "projected_nav_usd":marks[-1]["nav_usd"],"projected_cash_usd":marks[-1]["cash_usd"]}}
    approval={"schema":r.APPROVAL_SCHEMA,"broker_orders":False,
              "operator_approved_discontinuous_hold_policy":True,
              "operator_reviewed_price_and_actions":True,"review_evidence_sha256":"a"*64,
              "candidate_sha256":r.digest(json.dumps(c,sort_keys=True,separators=(",",":"),allow_nan=False).encode()),
              "candidate":c}
    s3.seed(r.key(RESUME,"approval"),approval,clock(RESUME,11,0))
    return s3,st


def market(prior,day):
    prices={"QQQ":630.0,"TQQQ":44.0}
    return model.SessionMarket(day,prices.copy(),prices.copy(),prices.copy(),
                               {"QQQ":0.0,"TQQQ":0.0},{"QQQ":0.0,"TQQQ":0.0})


def run(s3,day,fetch=market):
    s3.now=clock(day)
    return r.run_current(s3,resume=RESUME,now=s3.now,market_fetch=fetch)


def summary(s3,day):
    return r.summarize(s3,resume=RESUME,due_session=day,now=clock(day,22,0))


def test_integrated_sell_hold_buy_and_gap_aware_reader():
    s3,anchor=fixture()
    original=deepcopy(s3.objects)
    for day in DAYS:
        assert run(s3,day)["status"]=="RECOVERY_SEGMENT_PAIR_STORED"
    receipts=[r.read(s3,r.key(RESUME,"sessions",day))["payload"] for day in DAYS]
    assert {t["side"] for t in receipts[0]["trades"]}=={"SELL"}
    assert receipts[1]["trades"]==[]
    assert {t["side"] for t in receipts[2]["trades"]}=={"BUY"}
    assert receipts[0]["start_state"]["initial_equity"]==anchor["initial_equity"]
    assert receipts[0]["start_state"]["trade_count"]==12
    assert receipts[2]["state"]["trade_count"]==12+sum(len(x["trades"]) for x in receipts)
    assert all(s3.objects[k]==v for k,v in original.items())
    assert len(s3.writes)==6 and all(k.startswith(r.prefix(RESUME)) for k in s3.writes)
    report=summary(s3,DAYS[-1])
    assert report["missing_original_sessions"]==list(GAP)
    assert report["current_nav_usd"]==receipts[-1]["state"]["last_equity"]
    assert report["continuous_paper_performance_verified"] is False


def test_crash_after_paper_recovers_continuity_without_fetch_or_trade_replay():
    s3,_=fixture()
    s3.fail_key=r.key(RESUME,"continuity",RESUME)
    with pytest.raises(StorageError,match="500"):run(s3,RESUME)
    assert len(s3.writes)==1
    before=deepcopy(s3.objects[r.key(RESUME,"sessions",RESUME)])
    def forbidden(*a):raise AssertionError("must not re-fetch")
    assert run(s3,RESUME,forbidden)["status"]=="RECOVERY_EXISTING_PAIR_VERIFIED_NO_REPLAY"
    assert run(s3,RESUME,forbidden)["status"]=="RECOVERY_EXISTING_PAIR_VERIFIED_NO_REPLAY"
    assert len(s3.writes)==2 and s3.objects[r.key(RESUME,"sessions",RESUME)]==before


def test_missing_later_session_does_not_show_current_nav():
    s3,_=fixture()
    run(s3,RESUME)
    out=summary(s3,DAYS[1])
    assert out["current_nav_usd"] is None
    assert out["last_verified_segment_session"]==RESUME
    assert out["first_unverified_segment_session"]==DAYS[1]


def test_missing_predecessor_blocks_before_network():
    s3,_=fixture()
    with pytest.raises(ValueError,match="RECOVERY_PREDECESSOR_MISSING"):
        run(s3,DAYS[1],lambda *a:pytest.fail("no market request"))
    assert s3.writes==[]


def test_approval_after_open_blocks():
    s3,_=fixture()
    s3.objects[r.key(RESUME,"approval")]["time"]=clock(RESUME,14,30)
    with pytest.raises(ValueError,match="RECOVERY_APPROVAL_INVALID_OR_LATE"):run(s3,RESUME)
    assert s3.writes==[]


def test_original_ledger_overlap_blocks():
    s3,_=fixture()
    s3.seed(r.proof.PREFIX+"sessions/"+RESUME+".json",{})
    with pytest.raises(ValueError,match="ORIGINAL_BOOK_HAS_RECEIPT"):run(s3,RESUME)
    assert s3.writes==[]


def test_signal_replacement_blocks():
    s3,_=fixture()
    s3.objects["signals/2026-12-17.json"]["v"]="changed"
    with pytest.raises(ValueError,match="RECOVERY_APPROVED_SIGNAL_DRIFT"):run(s3,RESUME)
    assert s3.writes==[]


def test_write_cannot_target_original_or_approval():
    s3,_=fixture()
    for k in (r.proof.PREFIX+"sessions/"+RESUME+".json",r.key(RESUME,"approval")):
        with pytest.raises(ValueError,match="RECOVERY_WRITE_OUTSIDE_SEGMENT"):r.write_once(s3,k,{})
    assert s3.writes==[]


def test_tampered_gap_cash_blocks_even_with_rehashed_candidate():
    s3,_=fixture()
    k=r.key(RESUME,"approval")
    a=json.loads(s3.objects[k]["raw"])
    a["candidate"]["projection"]["gap_rows"][0]["cash_usd"]="2000"
    a["candidate_sha256"]=r.digest(json.dumps(a["candidate"],sort_keys=True,separators=(",",":"),allow_nan=False).encode())
    s3.objects[k]["raw"]=r.canonical(a)
    with pytest.raises(ValueError,match="RECOVERY_GAP_MARK_ACCOUNTING"):run(s3,RESUME)
    assert s3.writes==[]


def test_no_post_close_simulation_before_close():
    s3,_=fixture()
    with pytest.raises(RuntimeError,match="UNCOMPLETED_MARKET_SESSION"):
        r.run_current(s3,resume=RESUME,now=clock(RESUME,14,0),market_fetch=market)
    assert s3.writes==[]


def test_market_settlement_window_blocks_even_after_close():
    s3,_=fixture()
    with pytest.raises(RuntimeError,match="EPOCH5_WAIT_UNTIL_MARKET_DATA_SETTLED"):
        r.run_current(s3,resume=RESUME,now=clock(RESUME,21,5),market_fetch=market)
    assert s3.writes==[]
