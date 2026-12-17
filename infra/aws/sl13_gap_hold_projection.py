"""Research-only no-trade gap bridge for a prospective ST recovery.

The missing historical receipts stay missing. This projection is NOT Paper
execution evidence, does not establish that trades did or did not occur, and
does not authorize a writer. It measures a specifically chosen hold policy
from the last verified state, preserving capital and applying corporate actions
with the existing accounting model. All price inputs are injected and must be
independently qualified before any prospective recovery is authorized.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import math

import exchange_calendars as xcals
from stocklens import paper as model
from infra.aws import sl64_epoch5_prospective_runtime as runtime


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def project(*, anchor_state, anchor_session, resume_session, asof_utc, markets):
    """Return a non-executable estimate of carried holdings through missing days.

    Resume date must still be in the future relative to the real observation
    clock passed by the caller. Exactly one complete quote per intervening
    XNYS session is required; missing or duplicate inputs never imply zero
    return or zero corporate actions. This function does no network/S3 writes.
    """
    require(isinstance(asof_utc, datetime) and asof_utc.tzinfo is not None,
            "AWARE_OBSERVATION_CLOCK_REQUIRED")
    now = asof_utc.astimezone(timezone.utc)
    cal = xcals.get_calendar("XNYS")
    require(cal.is_session(anchor_session) and cal.is_session(resume_session),
            "ANCHOR_OR_RESUME_NOT_XNYS")
    require(anchor_session < resume_session, "RESUME_NOT_AFTER_ANCHOR")
    require(now < cal.session_open(resume_session).to_pydatetime(),
            "RESUME_OPEN_ALREADY_PASSED")
    require(anchor_state.get("last_mark_session") == anchor_session,
            "ANCHOR_STATE_SESSION_MISMATCH")
    state = deepcopy(anchor_state)
    require(set(state["shares"]) == set(model.SYMBOLS) and
            all(type(n) is int and n >= 0 for n in state["shares"].values()),
            "INVALID_ANCHOR_SHARES")
    fields = ("cash", "initial_equity", "last_equity", "peak_equity",
              "cumulative_fees", "cumulative_slippage_cost", "cumulative_dividends")
    require(all(type(state.get(k)) in (int, float) and math.isfinite(state[k])
                and state[k] >= 0 for k in fields)
            and state["initial_equity"] > 0 and state["last_equity"] > 0
            and state["peak_equity"] >= state["last_equity"]
            and type(state.get("trade_count")) is int and state["trade_count"] >= 0,
            "INVALID_ANCHOR_ECONOMICS")
    expected = [x.date().isoformat() for x in
                cal.sessions_in_range(anchor_session, resume_session)[1:-1]]
    require(bool(expected), "NO_GAP_TO_PROJECT")
    require([m.session_date for m in markets] == expected,
            "INCOMPLETE_OR_UNORDERED_GAP_QUOTES")
    rows = []
    for day, market in zip(expected, markets):
        require(cal.session_close(day).to_pydatetime() <= now,
                "GAP_SESSION_NOT_COMPLETED:" + day)
        # Existing production quote shape validation, not vendor attestation.
        evidence = runtime._quote_payload(market)
        actions = model._apply_corporate_actions(state, market)
        equity = model._portfolio_value(state, market.closes)
        require(math.isfinite(equity) and equity > 0, "INVALID_GAP_EQUITY")
        state["last_equity"] = equity
        state["peak_equity"] = max(state["peak_equity"], equity)
        state["last_mark_session"] = day
        rows.append({"session": day, "status": "HYPOTHETICAL_HOLD_MARK_NOT_PAPER",
                     "equity": equity, "cash": state["cash"],
                     "shares": deepcopy(state["shares"]),
                     "dividends_credited": actions["dividends_credited"],
                     "quote_sha256": evidence["quotes_and_actions_sha256"],
                     "trades_modelled": 0})
    require(all(state[k] == anchor_state[k] for k in
                ("trade_count", "cumulative_fees", "cumulative_slippage_cost",
                 "initial_equity", "last_executed_signal_date")),
            "GAP_PROJECTION_CHANGED_TRADE_HISTORY")
    return {"status": "RESEARCH_GAP_HOLD_PROJECTION_NOT_RECOVERY",
            "anchor_session": anchor_session, "prospective_resume_session": resume_session,
            "missing_sessions": expected, "rows": rows,
            "projected_state_not_authorized_for_execution": state,
            "projected_return_since_initial": state["last_equity"] / state["initial_equity"] - 1,
            "projected_drawdown": state["last_equity"] / state["peak_equity"] - 1,
            "historical_receipts_created": False, "actual_trade_history_verified": False,
            "live_vendor_qualified": False, "broker_orders": False,
            "recovery_authorized": False, "continuous_paper_performance_verified": False}
