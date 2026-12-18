"""Opt-in forward ST recovery segment; never writes the original epoch.

The segment is deliberately separate from the old contiguous ledger. An
operator-approved immutable pre-open candidate is required. Actual deployment,
IAM scope and source/action review are separate release gates. No broker.
The caller must inject the S3 client and market acquisition dependency.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
import hashlib
import json
import math
import re

import exchange_calendars as xcals
from infra.aws import sl11_sl13_deployed_readonly as proof
from infra.aws import sl64_epoch5_paper_economic_adapter as adapter
from infra.aws import sl64_epoch5_prospective_runtime as runtime
from stocklens import paper as model

SCHEMA = "stocklens-st-recovery-segment-v1"
APPROVAL_SCHEMA = "stocklens-st-recovery-approval-v1"
MODE = "SHADOW_ONLY_NO_BROKER_ACTIONS"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def canonical(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def version(v):
    return isinstance(v,str) and v not in ("","null")


def prefix(resume):
    need(isinstance(resume,str) and re.fullmatch(r"20\d\d-\d\d-\d\d",resume),
         "INVALID_RECOVERY_SEGMENT_DATE")
    need(xcals.get_calendar("XNYS").is_session(resume) and resume > proof.GAP,
         "INVALID_RECOVERY_SEGMENT_SESSION")
    return proof.PREFIX+"recovery/"+resume+"/"


def key(resume,kind,day=None):
    if kind=="approval":
        need(day is None,"APPROVAL_HAS_NO_DAY")
        return prefix(resume)+"approval.json"
    need(kind in ("sessions","continuity") and isinstance(day,str)
         and re.fullmatch(r"20\d\d-\d\d-\d\d",day)
         and day>=resume and xcals.get_calendar("XNYS").is_session(day),
         "INVALID_SEGMENT_RECEIPT_KEY")
    return prefix(resume)+kind+"/"+day+".json"


def read(s3,k):
    v=proof.inventory(s3,k)
    if v is None:
        return None
    rec=adapter._verified(s3,k)
    need(rec["version_id"]==v and proof.inventory(s3,k)==v,"SEGMENT_VERSION_DRIFT")
    # Adapter permits missing metadata for signals. Recovery receipts don't.
    h=s3.head_object(Bucket=proof.BUCKET,Key=k,VersionId=v)
    need(h.get("VersionId")==v and h.get("Metadata",{}).get("sha256")==rec["sha256"],
         "SEGMENT_RECEIPT_METADATA_MISMATCH")
    return rec


def write_once(s3,k,payload):
    # Even a programming mistake must not target the old book or approvals.
    suffix=k.removeprefix(proof.PREFIX+"recovery/")
    match=re.fullmatch(r"(20\d\d-\d\d-\d\d)/(sessions|continuity)/(20\d\d-\d\d-\d\d)\.json",suffix)
    need(match is not None and key(*match.groups())==k,"RECOVERY_WRITE_OUTSIDE_SEGMENT")
    raw=canonical(payload)
    need(len(raw)<=2_000_000,"SEGMENT_PAYLOAD_TOO_LARGE")
    existing=read(s3,k)
    if existing is not None:
        need(existing["sha256"]==digest(raw) and existing["payload"]==payload,
             "SEGMENT_IMMUTABLE_CONFLICT")
        return existing
    try:
        r=s3.put_object(Bucket=proof.BUCKET,Key=k,Body=raw,IfNoneMatch="*",
                        ContentType="application/json",Metadata={"sha256":digest(raw),"schema":SCHEMA})
        need(version(r.get("VersionId")),"SEGMENT_WRITE_VERSION_MISSING")
    except Exception as exc:
        code=str(getattr(exc,"response",{}).get("Error",{}).get("Code",""))
        if code not in ("412","PreconditionFailed"):
            raise
        r=None
    saved=read(s3,k)
    need(saved is not None and saved["sha256"]==digest(raw) and saved["payload"]==payload
         and (r is None or r["VersionId"]==saved["version_id"]),"SEGMENT_WRITE_READBACK")
    return saved


def load_approval(s3,resume):
    approved=read(s3,key(resume,"approval"))
    need(approved is not None,"RECOVERY_APPROVAL_MISSING")
    doc=approved["payload"]
    c=doc["candidate"]
    raw=json.dumps(c,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    cal=xcals.get_calendar("XNYS")
    opening=cal.session_open(resume).to_pydatetime()
    prior=cal.previous_session(resume).date().isoformat()
    prior_close=cal.session_close(prior).to_pydatetime()
    need(doc.get("schema")==APPROVAL_SCHEMA and doc.get("broker_orders") is False
         and doc.get("operator_approved_discontinuous_hold_policy") is True
         and doc.get("operator_reviewed_price_and_actions") is True
         and re.fullmatch("[0-9a-f]{64}",doc.get("review_evidence_sha256",""))
         and doc.get("candidate_sha256")==digest(raw)
         and c.get("schema")=="stocklens-forward-gap-recovery-candidate-v1"
         and c.get("book")==proof.BOOK and c.get("resume_session")==resume
         and c.get("recovery_authorized") is False and c.get("broker_orders") is False
         and c.get("anchor_session")==proof.PRIOR
         and prior_close<=adapter._time(c["checked_utc"])<=approved["saved_utc"]<opening,
         "RECOVERY_APPROVAL_INVALID_OR_LATE")
    # Review is an operator attestation, not a claim of independent validation.
    return approved,c


def original_anchor(s3,c):
    anchor=proof.gap_anchor(s3)
    for name in ("anchor_paper_version","anchor_paper_sha256",
                 "anchor_continuity_version","anchor_continuity_sha256"):
        need(anchor[name]==c[name],"RECOVERY_ANCHOR_DRIFT")
    cal=xcals.get_calendar("XNYS")
    expected=[d.date().isoformat() for d in
              cal.sessions_in_range(proof.PRIOR,c["resume_session"])[1:-1]]
    need(c["missing_sessions"]==expected and 0<len(expected)<=5,"RECOVERY_GAP_COVERAGE")
    for d in expected:
        for kind in ("sessions","continuity"):
            need(proof.inventory(s3,proof.PREFIX+kind+"/"+d+".json") is None,
                 "ORIGINAL_GAP_CHANGED")
    return anchor


def carried_state(anchor,c):
    s=deepcopy(anchor["state"])
    p=c["projection"]
    need(p.get("status")=="HYPOTHETICAL_DAILY_CLOSE_VALUATION_NOT_RECOVERY"
         and p.get("shares")==s["shares"]
         and p.get("recovery_authorized") is False
         and [r["session"] for r in p["gap_rows"]]==c["missing_sessions"],
         "RECOVERY_PROJECTION_INVALID")
    for r in p["gap_rows"]:
        div=float(r["dividend_credit_usd_single_vendor"])
        closes={k:float(v) for k,v in r["close_usd"].items()}
        need(math.isfinite(div) and div>=0 and set(closes)==set(model.SYMBOLS)
             and all(math.isfinite(x) and x>0 for x in closes.values()),"RECOVERY_GAP_MARK_INVALID")
        s["cash"]+=div
        s["cumulative_dividends"]+=div
        equity=model._portfolio_value(s,closes)
        need(math.isclose(equity,float(r["nav_usd"]),abs_tol=1e-5,rel_tol=0)
             and math.isclose(s["cash"],float(r["cash_usd"]),abs_tol=1e-5,rel_tol=0),
             "RECOVERY_GAP_MARK_ACCOUNTING")
        s["last_equity"]=equity
        s["peak_equity"]=max(s["peak_equity"],equity)
        s["last_mark_session"]=r["session"]
    need(math.isclose(s["last_equity"],float(p["projected_nav_usd"]),abs_tol=1e-5,rel_tol=0)
         and math.isclose(s["cash"],float(p["projected_cash_usd"]),abs_tol=1e-5,rel_tol=0),
         "RECOVERY_PROJECTED_TOTAL_MISMATCH")
    return s


def pin(rec):
    return {k:rec[k] for k in ("key","version_id","sha256")}


def signal_for(s3,day,now,c):
    prior,prior_close,opening,closing=adapter.session_times(day)
    need(adapter._time(now)>closing,"RECOVERY_SIGNAL_CHECK_BEFORE_CLOSE")
    k="signals/"+prior+".json"
    sig=adapter._verified(s3,k)
    need(proof.inventory(s3,k)==sig["version_id"],"RECOVERY_SIGNAL_VERSION_DRIFT")
    p=sig["payload"]
    need(p.get("mode")==MODE and p.get("execution_plan",{}).get("broker_actions_enabled") is False
         and p.get("latest",{}).get("asof_date")==prior
         and prior_close<=adapter._time(p["generated_at_utc"])<=sig["saved_utc"]<opening,
         "RECOVERY_LAG1_NOT_PREOPEN")
    if day==c["resume_session"]:
        need((k,sig["version_id"],sig["sha256"])==
             (c["next_signal_key"],c["next_signal_version"],c["next_signal_sha256"]),
             "RECOVERY_APPROVED_SIGNAL_DRIFT")
    return sig


def verify_pair(p,ct,approval,day,previous):
    doc=p["payload"]
    need(doc.get("schema")==SCHEMA and doc.get("session")==day and doc.get("book")==proof.BOOK
         and doc.get("approval")==pin(approval) and doc.get("previous")==previous
         and doc.get("mode")==MODE and doc.get("broker_orders_authorized") is False
         and doc.get("broker_fills_observed") is False
         and doc.get("state",{}).get("last_mark_session")==day,
         "RECOVERY_PAPER_INVALID")
    expected={"schema":SCHEMA,"session":day,"paper":pin(p),"previous":previous,
              "approval":pin(approval),"broker_orders":False,
              "status":"DISCONTINUOUS_MODELED_SEGMENT"}
    if ct is not None:
        need(ct["payload"]==expected,"RECOVERY_CONTINUITY_DRIFT")
    return expected


def original_absent(s3,day):
    for kind in ("sessions","continuity"):
        need(proof.inventory(s3,proof.PREFIX+kind+"/"+day+".json") is None,
             "ORIGINAL_BOOK_HAS_RECEIPT_REVIEW_DUAL_WRITER")


def verify_accounting(doc,state,signal,day):
    """Reconcile persisted accounting, not order execution or vendor claims."""
    from infra.aws.epoch5_daily_audit import reconcile
    need(doc["start_state"]==state and doc["signal"]==pin(signal),
         "RECOVERY_EXISTING_PAPER_SOURCE_DRIFT")
    runtime.verify_receipt_quote_snapshot(doc,day)
    q=doc["market_evidence"]["selected_quote_snapshot"]
    need(all(v==0 for v in q["split_ratios"].values()),"RECOVERY_SPLIT_REVIEW_REQUIRED")
    reconcile(doc)
    end=doc["state"]
    row=doc["row"]
    need(end["initial_equity"]==state["initial_equity"]
         and end["trade_count"]==state["trade_count"]+len(doc["trades"])
         and end["last_executed_signal_date"]==signal["payload"]["latest"]["asof_date"]
         and row["signal_date"]==end["last_executed_signal_date"]
         and end["peak_equity"]==max(state["peak_equity"],end["last_equity"])
         and math.isclose(end["cumulative_fees"],row["cumulative_fees"],abs_tol=1e-5,rel_tol=0)
         and math.isclose(end["cumulative_slippage_cost"],row["cumulative_slippage_cost"],abs_tol=1e-5,rel_tol=0)
         and math.isclose(end["cumulative_dividends"],state["cumulative_dividends"]+row["dividends_credited_session"],abs_tol=1e-5,rel_tol=0),
         "RECOVERY_PERSISTED_ACCOUNTING_DRIFT")


def run_current(s3,*,resume,now,market_fetch):
    """Injected ST runtime; actual deployment requires isolated IAM/release."""
    now=adapter._time(now)
    day=runtime.session_from_clock(now)
    need(day is not None and day>=resume,"RECOVERY_NOT_CURRENT_SESSION")
    approval,c=load_approval(s3,resume)
    anchor=original_anchor(s3,c)
    cal=xcals.get_calendar("XNYS")
    prev=cal.previous_session(day).date().isoformat()
    state=carried_state(anchor,c)
    previous={"kind":"GAP_ANCHOR","paper_sha256":c["anchor_paper_sha256"],
              "continuity_sha256":c["anchor_continuity_sha256"]}
    # Replay only the chain of already-persisted receipts, never old trades.
    for t in cal.sessions_in_range(resume,day)[:-1]:
        d=t.date().isoformat()
        original_absent(s3,d)
        old=read(s3,key(resume,"sessions",d))
        ct=read(s3,key(resume,"continuity",d))
        need(old is not None and ct is not None,"RECOVERY_PREDECESSOR_MISSING")
        verify_pair(old,ct,approval,d,previous)
        verify_accounting(old["payload"],state,signal_for(s3,d,now,c),d)
        state=deepcopy(old["payload"]["state"])
        previous={"kind":"SEGMENT","paper":pin(old),"continuity":pin(ct)}
    need(state["last_mark_session"]==prev,"RECOVERY_PRIOR_MARK_MISSING")
    original_absent(s3,day)
    signal=signal_for(s3,day,now,c)
    pk,ck=key(resume,"sessions",day),key(resume,"continuity",day)
    saved=read(s3,pk)
    ct=read(s3,ck)
    if saved is not None:
        expected=verify_pair(saved,ct,approval,day,previous)
        verify_accounting(saved["payload"],state,signal,day)
        if ct is None:
            ct=write_once(s3,ck,expected)
        return {"status":"RECOVERY_EXISTING_PAIR_VERIFIED_NO_REPLAY","paper":pin(saved),
                "continuity":pin(ct),"broker_orders":False,"continuous_paper_performance_verified":False}
    need(ct is None,"RECOVERY_CONTINUITY_WITHOUT_PAPER")
    market=market_fetch(prev,day)
    need(market.session_date==day,"RECOVERY_WRONG_MARKET_SESSION")
    evidence=runtime._quote_payload(market)
    need(all(v==0 for v in market.split_ratios.values()),"RECOVERY_SPLIT_REVIEW_REQUIRED")
    before=deepcopy(state)
    actions=model._apply_corporate_actions(state,market)
    trades=model.rebalance_if_required(state,signal["payload"],market,False)
    row=model.mark_session(state,signal["payload"],market,trades,actions,False)
    need(state["initial_equity"]==before["initial_equity"]
         and state["trade_count"]==before["trade_count"]+len(trades)
         and state["cash"]>=-1e-7,"RECOVERY_ACCOUNTING")
    payload={"schema":SCHEMA,"session":day,"book":proof.BOOK,"mode":MODE,
             "broker_orders_authorized":False,"broker_fills_observed":False,
             "approval":pin(approval),"previous":previous,"signal":pin(signal),
             "market_evidence":evidence,"start_state":before,"state":state,
             "row":row,"trades":trades}
    # Original ledger is still missing and never written by this module.
    original_anchor(s3,c)
    original_absent(s3,day)
    verify_accounting(payload,before,signal,day)
    need(pin(signal_for(s3,day,now,c))==pin(signal),"RECOVERY_SIGNAL_CHANGED_BEFORE_WRITE")
    saved=write_once(s3,pk,payload)
    ct=write_once(s3,ck,verify_pair(saved,None,approval,day,previous))
    return {"status":"RECOVERY_SEGMENT_PAIR_STORED","paper":pin(saved),
            "continuity":pin(ct),"broker_orders":False,"continuous_paper_performance_verified":False}


def summarize(s3,*,resume,due_session,now):
    """Gap-aware private audit/portal read model, no writes and no false NAV."""
    approval,c=load_approval(s3,resume)
    anchor=original_anchor(s3,c)
    state=carried_state(anchor,c)
    previous={"kind":"GAP_ANCHOR","paper_sha256":c["anchor_paper_sha256"],
              "continuity_sha256":c["anchor_continuity_sha256"]}
    cal=xcals.get_calendar("XNYS")
    now=adapter._time(now)
    need(due_session>=resume and cal.is_session(due_session) and cal.session_close(due_session).to_pydatetime()<now,"INVALID_SEGMENT_DUE")
    rows=[]
    missing=None
    for t in cal.sessions_in_range(resume,due_session):
        d=t.date().isoformat()
        original_absent(s3,d)
        p,ct=read(s3,key(resume,"sessions",d)),read(s3,key(resume,"continuity",d))
        if p is None or ct is None:
            missing=d
            break
        verify_pair(p,ct,approval,d,previous)
        doc=p["payload"]
        verify_accounting(doc,state,signal_for(s3,d,now,c),d)
        state=deepcopy(doc["state"])
        previous={"kind":"SEGMENT","paper":pin(p),"continuity":pin(ct)}
        rows.append({"session":d,"nav_usd":state["last_equity"],"trade_count":len(doc["trades"]),
                     "paper_version":p["version_id"],"status":"MODELED_DISCONTINUOUS_SEGMENT"})
    return {"kind":"ST_RECOVERY_SEGMENT_READ_ONLY_V1","resume_session":resume,
            "original_verified_through":proof.PRIOR,"missing_original_sessions":c["missing_sessions"],
            "gap_projection_is_hypothetical":True,"continuous_paper_performance_verified":False,
            "rows":rows,"asof_due_session":due_session,"first_unverified_segment_session":missing,
            "current_nav_usd":None if missing or not rows else rows[-1]["nav_usd"],
            "last_verified_segment_session":rows[-1]["session"] if rows else None,
            "last_verified_segment_nav_usd":rows[-1]["nav_usd"] if rows else None,
            "broker_orders":False}
