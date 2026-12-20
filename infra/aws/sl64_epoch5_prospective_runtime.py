"""Forward-only ST Epoch5 modeled Paper + exact-version crash recovery.

The scheduled Lambda derives its exchange session solely from the real clock,
never from a user-provided event date. An already committed immutable Paper
receipt is recovered by finalizing only its missing Continuity: no quote
refetch, no re-execution of trades, no duplicate Paper versions.

Live quotes are validated by stocklens.paper's complete Yahoo 1-minute
session checks. Yahoo is ONE vendor, NOT independent price corroboration;
every receipt makes that limitation explicit. No broker APIs are ever used.
"""
from __future__ import annotations

from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
from numbers import Real
import hashlib
from copy import deepcopy
import json
import math
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

from infra.aws import sl64_epoch5_paper_economic_adapter as adapter
from infra.aws import sl64_epoch5_immutable_store as store
from stocklens import paper as model

NY=ZoneInfo("America/New_York")
FIRST=store.FIRST
VENDOR="YFINANCE_1M_RAW"
SOURCE_SCHEMA="sl63-yahoo-single-vendor-1m-quote-evidence-v1"


class ProspectivePaperBlocked(RuntimeError):
    pass


def require(ok,why):
    if not ok:raise ProspectivePaperBlocked(why)


def session_from_clock(now):
    now=adapter._time(now)
    local=now.astimezone(NY).date().isoformat()
    cal=xcals.get_calendar("XNYS")
    if not cal.is_session(local):
        return None
    _,_,_,close=adapter._market_clock(local,now)
    # This limit prohibits processing a missing day later: no backfill.
    require(now>=close+timedelta(minutes=15),
            "EPOCH5_WAIT_UNTIL_MARKET_DATA_SETTLED")
    require(now<=close+timedelta(hours=5),
            "EPOCH5_PROSPECTIVE_WINDOW_EXPIRED_NO_BACKFILL")
    store.validate_session(local)
    return local


# Dated known distribution-risk sessions, not declared amounts or an
# evergreen calendar. A zero here is ambiguous until issuer review; on other
# dates provider-reported zero still is not independent action verification.
# QQQ US 12/21: https://www.wallstreethorizon.com/QQQ-dividend-calendar
# TQQQ 12/23 schedule: https://www.proshares.com/resources/distributions/distribution-schedule
# Observed 2026-12-20. If a schedule changes, review and update this guard.
EXPECTED_DISTRIBUTION_REVIEW = {"2026-12-21": "QQQ", "2026-12-23": "TQQQ"}


def strict_session_market(prior, day, *, base_fetch=None, daily_fetch=None):
    """Catch missing/NaN daily actions that the legacy model maps to zero.

    Two requests to the SAME provider; no independent price or action proof.
    Only the prospective ST path is changed, never frozen decision rules.
    """
    cal = xcals.get_calendar("XNYS")
    require(cal.is_session(day) and cal.previous_session(day).date().isoformat() == prior,
            "ST_MARKET_NONCONSECUTIVE_SESSION")
    market = (base_fetch or model.fetch_execution_market)(prior, day)
    require(type(market) is model.SessionMarket and market.session_date == day
            and market.source == VENDOR, "ST_MARKET_NOT_YFINANCE_CURRENT_SESSION")
    _quote_payload(market)
    if daily_fetch is None:
        import yfinance as yf
        def daily_fetch(symbol):
            return yf.Ticker(symbol).history(start=day,
                end=(date.fromisoformat(day)+timedelta(days=1)).isoformat(),
                interval="1d", auto_adjust=False, actions=True, prepost=False)
    for symbol in model.SYMBOLS:
        frame = daily_fetch(symbol)
        require(frame is not None and len(frame) == 1 and
                {"Close", "Dividends", "Stock Splits"} <= set(frame.columns),
                "ST_DAILY_ACTION_ROW_MISSING:"+symbol)
        require(frame.columns.is_unique, "ST_DAILY_ACTION_DUPLICATE_COLUMN:"+symbol)
        idx = frame.index[0]
        require(getattr(idx, "tzinfo", None) is not None and
                idx.tz_convert("America/New_York").date().isoformat() == day,
                "ST_DAILY_ACTION_WRONG_SESSION:"+symbol)
        for name in ("Close", "Dividends", "Stock Splits", "Capital Gains"):
            if name not in frame.columns:
                continue
            v = frame[name].iloc[0]
            require(isinstance(v, Real) and not isinstance(v, bool) and math.isfinite(v)
                    and (v > 0 if name == "Close" else v >= 0),
                    "ST_DAILY_ACTION_INVALID_VALUE:"+symbol)
            if name == "Capital Gains":
                require(v == 0, "ST_CAPITAL_GAINS_REVIEW_REQUIRED:"+symbol)
        row = frame.iloc[0]
        close, div, split = (float(row[k]) for k in ("Close", "Dividends", "Stock Splits"))
        require(abs(Decimal(str(close))-Decimal(str(market.closes[symbol]))) <= Decimal("0.01"),
                "ST_DAILY_MINUTE_CLOSE_DISAGREEMENT:"+symbol)
        require(abs(div-market.dividends[symbol]) <= 1e-8 and
                abs(split-market.split_ratios[symbol]) <= 1e-8
                and (div == 0) == (market.dividends[symbol] == 0)
                and (split == 0) == (market.split_ratios[symbol] == 0),
                "ST_DAILY_ACTION_DISAGREEMENT:"+symbol)
        if EXPECTED_DISTRIBUTION_REVIEW.get(day) == symbol:
            require(div > 0, "ST_SCHEDULED_DISTRIBUTION_UNRESOLVED:"+symbol)
    return market


def _quote_payload(market):
    require(type(market) is model.SessionMarket
            and market.source==VENDOR,
            "EPOCH5_NOT_REAL_YFINANCE_1M_MARKET")
    quote={"session":market.session_date,"vendor":VENDOR,
           "prices_0931":market.prices_0931,
           "prices_0932":market.prices_0932,
           "closes":market.closes,
           "dividends":market.dividends,
           "split_ratios":market.split_ratios}
    require(all(set(getattr(market,key))==set(model.SYMBOLS)
                for key in ("prices_0931","prices_0932","closes",
                            "dividends","split_ratios")),
            "EPOCH5_MISSING_QUOTE_OR_ACTION_SYMBOL")
    for kind in ("prices_0931","prices_0932","closes"):
        require(all(type(x) in (int,float) and math.isfinite(x) and x>0
                    for x in getattr(market,kind).values()),
                "EPOCH5_PRICE_NOT_FINITE_POSITIVE")
    for kind in ("dividends","split_ratios"):
        require(all(type(x) in (int,float) and math.isfinite(x) and x>=0
                    for x in getattr(market,kind).values()),
                "EPOCH5_ACTION_NONFINITE_OR_NEGATIVE")
    raw=store.canonical(quote)
    return {
        "schema":SOURCE_SCHEMA,
        "single_vendor":VENDOR,
        "fully_covered_regular_session_by_model_fetch":True,
        "modeled_fill_bar_minutes_et":["09:31","09:32"],
        "quotes_and_actions_sha256":hashlib.sha256(raw).hexdigest(),
        "selected_quote_snapshot":deepcopy(quote),
        "raw_vendor_payload_archived":False,
        "independent_second_vendor_verified":False,
        "broker_fill_verified":False,
        "synthetic_quotes":False,
    }



def snapshot_actions(paper, quote):
    """Recompute ex-date model credit from pre-trade holdings and pinned actions.

    This is modeled cash accounting, not a broker payment/settlement claim.
    Splits precede dividends in the frozen model. Reject fractional shares.
    """
    start, end, row = (paper.get(k) for k in ("start_state", "state", "row"))
    require(all(type(x) is dict for x in (start, end, row)),
            "PAPER_ACTION_STATE_MISSING")
    before = start.get("shares")
    require(type(before) is dict and set(before) == set(model.SYMBOLS) and
            all(type(n) is int and n >= 0 for n in before.values()),
            "PAPER_ACTION_START_SHARES_INVALID")
    adjusted = dict(before)
    for sym in model.SYMBOLS:
        ratio = quote["split_ratios"][sym]
        if ratio:
            count = before[sym] * ratio
            require(math.isfinite(count) and
                    math.isclose(count, round(count), rel_tol=0, abs_tol=1e-9),
                    "PAPER_ACTION_FRACTIONAL_SPLIT")
            adjusted[sym] = round(count)
    credit = sum(adjusted[s] * quote["dividends"][s] for s in model.SYMBOLS)
    def amount(value):
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    cumulative = start.get("cumulative_dividends")
    require(amount(credit) and amount(cumulative), "PAPER_ACTION_INVALID_CREDIT")
    for value, expected in ((row.get("dividends_credited_session"), credit),
                            (row.get("cumulative_dividends"), cumulative + credit),
                            (end.get("cumulative_dividends"), cumulative + credit)):
        require(amount(value) and math.isclose(value, expected, rel_tol=0, abs_tol=1e-5),
                "PAPER_ACTION_DIVIDEND_CREDIT_MISMATCH")
    # Independently reconcile the share transition even when a split is present.
    shares = dict(adjusted)
    for trade in paper["trades"]:
        symbol, side, qty = trade.get("symbol"), trade.get("side"), trade.get("qty")
        require(symbol in shares and side in ("BUY", "SELL") and
                type(qty) is int and qty > 0, "PAPER_ACTION_TRADE_INVALID")
        shares[symbol] += qty if side == "BUY" else -qty
        require(shares[symbol] >= 0, "PAPER_ACTION_NEGATIVE_SHARES")
    ending = end.get("shares")
    require(type(ending) is dict and set(ending) == set(model.SYMBOLS) and
            all(type(n) is int for n in ending.values()) and ending == shares and
            all(type(row.get(s.lower()+"_shares")) is int and
                row[s.lower()+"_shares"] == shares[s] for s in model.SYMBOLS),
            "PAPER_ACTION_SHARE_TRANSITION_MISMATCH")
    return adjusted


def verify_receipt_quote_snapshot(paper, session):
    """Check stored selected inputs against digest and receipt; never attest a vendor.

    Historical receipts contain only a digest. Do not fabricate missing inputs
    or rewrite those receipts. Their snapshot status remains explicitly unknown.
    """
    ev=paper.get("market_evidence") or {}
    digest=ev.get("quotes_and_actions_sha256")
    require(ev.get("schema")==SOURCE_SCHEMA and
            ev.get("single_vendor")==VENDOR and
            ev.get("synthetic_quotes") is False and
            ev.get("independent_second_vendor_verified") is False and
            isinstance(digest,str) and store.SHA_RE.fullmatch(digest) is not None,
            "PAPER_VENDOR_EVIDENCE_UNVERIFIED")
    if "selected_quote_snapshot" not in ev:
        require("raw_vendor_payload_archived" not in ev,
                "PAPER_QUOTE_SNAPSHOT_MISSING")
        return "LEGACY_HASH_ONLY_NOT_REPLAYABLE"
    q=ev["selected_quote_snapshot"]
    kinds=("prices_0931","prices_0932","closes","dividends","split_ratios")
    require(type(q) is dict and set(q)=={"session","vendor",*kinds} and
            q["session"]==session and q["vendor"]==VENDOR and
            ev.get("raw_vendor_payload_archived") is False,
            "PAPER_QUOTE_SNAPSHOT_IDENTITY_MISMATCH")
    for kind in kinds:
        values=q[kind]
        require(type(values) is dict and set(values)==set(model.SYMBOLS) and
                all(type(v) in (int,float) and math.isfinite(v) and
                    (v>0 if kind in kinds[:3] else v>=0)
                    for v in values.values()), "PAPER_QUOTE_SNAPSHOT_INVALID_VALUES")
    require(store.digest(store.canonical(q))==digest,
            "PAPER_QUOTE_SNAPSHOT_DIGEST_MISMATCH")
    row=paper.get("row") or {}
    for symbol in model.SYMBOLS:
        require(row.get(symbol.lower()+"_close")==q["closes"][symbol],
                "PAPER_QUOTE_SNAPSHOT_CLOSE_MISMATCH")
    trades=paper.get("trades")
    require(type(trades) is list,"PAPER_QUOTE_SNAPSHOT_TRADES_MISSING")
    for trade in trades:
        require(type(trade) is dict,"PAPER_QUOTE_SNAPSHOT_TRADE_INVALID")
        symbol=trade.get("symbol")
        side=trade.get("side")
        field={"SELL":"prices_0931","BUY":"prices_0932"}.get(side)
        require(symbol in model.SYMBOLS and field is not None and
                trade.get("time_et")==("09:31" if side=="SELL" else "09:32") and
                trade.get("execution_session")==session and
                trade.get("reference_price")==q[field][symbol],
                "PAPER_QUOTE_SNAPSHOT_FILL_MISMATCH")
    snapshot_actions(paper,q)
    return "SELECTED_INPUTS_DIGEST_AND_RECEIPT_MATCH_SINGLE_VENDOR"


def _s3_missing(exc):
    return (getattr(exc,"response",{}) or {}).get("Error",{}).get("Code") in (
        "NoSuchKey","404","NotFound")


def _read_or_absent(s3,key):
    try:
        return adapter._verified(s3,key)
    except Exception as exc:
        code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
        if code in ("403", "AccessDenied") or _s3_missing(exc):
            if not hasattr(s3, "list_object_versions"):
                raise
            listing = s3.list_object_versions(Bucket=store.ST_BUCKET, Prefix=key, MaxKeys=10)
            if (listing.get("IsTruncated") is False
                    and not listing.get("Versions") and not listing.get("DeleteMarkers")):
                return None
        raise


def _check_prior(s3,session,now):
    prior,priorclose,opening,closing=adapter._market_clock(session,now)
    _,_,firstopening,_=adapter.session_times(store.FIRST)
    approval=adapter._approval(s3,FIRST,firstopening)
    signal=adapter._source_signal(
        s3,session,prior,priorclose,opening,approval)
    state,prev_paper,prev_continuity,bootstrap=adapter._previous_state(
        s3,session,FIRST)
    return signal,prev_paper,prev_continuity,bootstrap,state


def resume_existing_paper_if_any(s3,session,now):
    """Recover only persisted, pinned verified Paper; NEVER recalculate trades."""
    paper=_read_or_absent(s3,store.key_for("sessions",session))
    if paper is None:
        return None
    signal,prev_paper,prev_continuity,bootstrap,prior_state=_check_prior(s3,session,now)
    g=adapter._verified(s3,store.key_for("genesis"))
    require(g["payload"].get("book")==store.EPOCH and
            g["payload"].get("first_session")==FIRST and
            g["payload"].get("old_book_transferred") is False,
            "EPOCH5_GENESIS_MISSING_OR_UNTRUSTED")
    p=paper["payload"]
    require(p.get("book")==store.EPOCH and
            p.get("session")==session and
            p.get("mode")=="SHADOW_ONLY_NO_BROKER_ACTIONS" and
            p.get("broker_orders_authorized") is False and
            p.get("broker_fills_observed") is False and
            p.get("state",{}).get("last_mark_session")==session and
            p.get("row",{}).get("session_date")==session and
            type(p.get("trades")) is list,
            "EXISTING_PAPER_NOT_COMPLETE_MODELLED_SHADOW")
    pinned=p.get("signal") or {}
    require(pinned.get("key")==signal["key"] and
            pinned.get("version_id")==signal["version_id"] and
            pinned.get("sha256")==signal["sha256"],
            "EXISTING_PAPER_SIGNAL_SOURCE_DRIFT")
    require(p.get("prior_paper_sha256")==(
                prev_paper["sha256"] if prev_paper else None)
            and p.get("prior_continuity_sha256")==(
                prev_continuity["sha256"] if prev_continuity else None),
            "EXISTING_PAPER_PRIOR_CHAIN_DRIFT")
    require(p.get("start_state")==prior_state,"EXISTING_PAPER_START_STATE_DRIFT")
    snapshot_status=verify_receipt_quote_snapshot(p,session)
    # This reference is deliberately deterministic and based on stored
    # Paper version/hash. A 500 after the Paper write cannot double-trade.
    cont={
        "book":store.EPOCH,"session":session,
        "status":"MODELLED_RECEIPT_NOT_INDEPENDENTLY_QUALIFIED",
        "broker_orders":False,"broker_fills":False,
        "previous_record_sha256":(
             prev_continuity["sha256"] if prev_continuity else None),
        "evidence":{"paper_sha256":paper["sha256"],
                    "paper_key":paper["key"],
                    "paper_version_id":paper["version_id"]},
    }
    store._continuity_shape(cont,session,store.VerifiedReceipt(
        key=paper["key"],version_id=paper["version_id"],
        sha256=paper["sha256"],byte_count=0,created=False))
    stored=store.put_once_or_identical(
        s3,key=store.key_for("continuity",session),payload=cont)
    return {
        "status":"EPOCH5_EXISTING_PAPER_CONTINUITY_VERIFIED_NO_TRADE_REPLAY",
        "book":store.EPOCH,"session":session,
        "paper_version_id":paper["version_id"],
        "paper_sha256":paper["sha256"],
        "continuity_version_id":stored.version_id,
        "continuity_sha256":stored.sha256,
        "continuity_created_now":stored.created,
        "economic_model_reexecuted":False,
        "quote_snapshot_status":snapshot_status,
        "new_paper_written":False,
        "independent_vendor_verified":False,
        "broker_orders":False,
    }


def run_current_session(s3,*,now,market_fetch=None):
    session=session_from_clock(now)
    if session is None:
        return {"status":"XNYS_CLOSED_NO_PAPER_WRITE","broker_orders":False}
    already=resume_existing_paper_if_any(s3,session,now)
    if already is not None:return already
    prior,_,_,_=adapter._market_clock(session,now)
    # Verify all immutable inputs BEFORE network calls or new writes.
    _check_prior(s3,session,now)
    fetch=market_fetch or strict_session_market
    market=fetch(prior,session)
    require(market.session_date==session,
            "EPOCH5_MODEL_FETCH_RETURNED_WRONG_SESSION")
    evidence=_quote_payload(market)
    result=adapter.build_and_store_pair(
        s3,session=session,market=market,observed_at_utc=now,
        market_evidence=evidence)
    return {**result,
            "source":"YFINANCE_1M_RAW_SINGLE_VENDOR_NOT_INDEPENDENTLY_ATTESTED",
            "broker_orders":False}
