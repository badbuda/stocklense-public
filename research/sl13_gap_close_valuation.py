"""Read-only hypothetical HOLD valuation from archived daily observations.

Never generate minute prices, execution receipts, or a recovery approval.
Revalidate raw bytes and every expected exchange date, not report labels alone.
Corporate action observations are single-vendor; splits are blocked until
price/share conventions are independently reconciled. No AWS client.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path

import exchange_calendars as xcals
from research import sl13_gap_observed_inputs as obs


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def decimal(value, *, positive=False):
    need(type(value) in (str, int, float, Decimal), "BAD_AMOUNT_TYPE")
    d = Decimal(str(value))
    need(d.is_finite() and (d > 0 if positive else d >= 0), "BAD_AMOUNT")
    return d


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    need(isinstance(value, datetime) and value.tzinfo is not None, "AWARE_TIME_REQUIRED")
    return value.astimezone(timezone.utc)


def value_gap(directory: Path, anchor: dict, *, now, resume_session: str):
    now = utc(now)
    report_path = directory / "report.json"
    need(not report_path.is_symlink() and report_path.is_file()
         and report_path.stat().st_size <= 1_000_000, "UNSAFE_REPORT")
    report = obs.decode(report_path.read_bytes())
    need(all(report.get(k, False) is False for k in
             ("historical_receipts_created", "current_paper_nav_verified",
              "independent_corporate_actions_verified", "broker_orders")), "CONFLICTING_REPORT_FLAGS")
    need(report.get("status") == "DAILY_CLOSES_CROSS_CHECKED_ACTIONS_SINGLE_VENDOR"
         and report.get("errors") == []
         and report.get("recovery_authorized") is False,
         "SOURCE_REPORT_BLOCKED")
    need(anchor.get("status") == "VERIFIED_LAST_STATE_GAP_STILL_BLOCKED"
         and anchor.get("recovery_executed") is False
         and anchor.get("last_verified_session") == obs.ANCHOR,
         "EXPECTED_ANCHOR_EVIDENCE_REQUIRED")
    cal = xcals.get_calendar("XNYS")
    need(cal.is_session(resume_session) and resume_session > obs.ANCHOR,
         "BAD_RESUME_SESSION")
    need(now < cal.session_open(resume_session).to_pydatetime(), "RESUME_OPEN_PASSED")
    days = [d.date().isoformat() for d in cal.sessions_in_range(obs.ANCHOR, resume_session)[1:-1]]
    need(0 < len(days) <= 5 and report["completed_gap_sessions"] == days,
         "GAP_SESSION_COVERAGE_MISMATCH")
    checked = utc(report["checked_utc"])
    need(checked <= now and all(cal.session_close(d).to_pydatetime()+timedelta(minutes=20) <= checked
                                for d in days), "REPORT_NOT_POST_CLOSE")
    need(report.get("anchor_session") == obs.ANCHOR, "REPORT_ANCHOR_MISMATCH")
    expected = {f"{d}_{s}_{v}.json": url for d in days for s in obs.SYMBOLS
                for v,url in obs.urls(s,d).items()}
    sources = report["sources"]
    need(len(sources) == len(expected)
         and {s["file"] for s in sources} == set(expected), "RAW_SOURCE_COVERAGE_MISMATCH")
    raw = {}
    for source in sources:
        name = source["file"]
        need(source["url"] == expected[name], "SOURCE_URL_MISMATCH")
        retrieved = utc(source["retrieved_utc"])
        need(checked <= retrieved <= now, "SOURCE_RETRIEVAL_TIME_MISMATCH")
        path = directory / name
        need(not path.is_symlink() and path.is_file() and path.stat().st_size <= 1_000_000,
             "UNSAFE_RAW_SOURCE")
        payload = path.read_bytes()
        need(len(payload) <= 1_000_000
             and hashlib.sha256(payload).hexdigest() == source["sha256"], "RAW_SOURCE_HASH_MISMATCH")
        raw[name] = obs.decode(payload)
    rows = [obs.verify(s,d,raw[f"{d}_{s}_yahoo.json"],raw[f"{d}_{s}_nasdaq.json"])
            for d in days for s in obs.SYMBOLS]
    need(rows == report["rows"] and all(r["corporate_action_independent_verification"] is False
         and r["execution_minute_price_qualified"] is False for r in report["rows"]), "DERIVED_ROWS_DO_NOT_MATCH_RAW")
    state = anchor["state"]
    need(state["last_mark_session"] == obs.ANCHOR
         and set(state["shares"]) == set(obs.SYMBOLS)
         and all(type(q) is int and q >= 0 for q in state["shares"].values()),
         "INVALID_ANCHOR_HOLDINGS")
    cash = decimal(state["cash"])
    initial = decimal(state["initial_equity"], positive=True)
    peak = decimal(state["peak_equity"], positive=True)
    last = decimal(state["last_equity"], positive=True)
    need(cash <= last, "ANCHOR_CASH_EXCEEDS_NAV")
    need(any(state["shares"].values()) or cash == last, "CASH_ONLY_NAV_MISMATCH")
    need(peak >= max(initial, last), "INVALID_ANCHOR_PEAK")
    shares = dict(state["shares"])
    marks = []
    for day in days:
        day_rows = [r for r in rows if r["session"] == day]
        credited = Decimal(0)
        prices = {}
        for row in day_rows:
            actions = row["corporate_actions_yahoo_reported"]
            need("splits" not in actions, "SPLIT_PRICE_CONVENTION_REQUIRES_REVIEW")
            symbol = row["symbol"]
            credited += shares[symbol] * decimal(actions.get("dividends", "0"))
            # Use the published Nasdaq raw close, cross-checked to one cent.
            prices[symbol] = decimal(row["nasdaq_close"], positive=True)
        cash += credited
        last = cash + sum(shares[s]*prices[s] for s in obs.SYMBOLS)
        peak = max(peak, last)
        marks.append({"session":day,"nav_usd":str(last),"cash_usd":str(cash),
                      "dividend_credit_usd_single_vendor":str(credited),
                      "close_usd":{s:str(p) for s,p in prices.items()},
                      "status":"HYPOTHETICAL_HOLD_MARK_NOT_EXECUTION"})
    return {"status":"HYPOTHETICAL_DAILY_CLOSE_VALUATION_NOT_RECOVERY",
            "anchor_session":obs.ANCHOR,"prospective_resume_session":resume_session,
            "anchor_paper_sha256":anchor.get("anchor_paper_sha256"),
            "anchor_continuity_sha256":anchor.get("anchor_continuity_sha256"),
            "gap_rows":marks,"shares":shares,"projected_cash_usd":str(cash),
            "projected_nav_usd":str(last),"projected_return":str(last/initial-1),
            "projected_drawdown":str(last/peak-1),
            "assumption":"NO_TRADES_DURING_MISSING_SESSIONS",
            "source_sha256":{s["file"]:s["sha256"] for s in sources},
            "corporate_actions_independently_verified":False,
            "anchor_aws_reverified_in_this_function":False,
            "historical_receipts_created":False,"recovery_authorized":False,
            "current_paper_nav_verified":False,"broker_orders":False}
