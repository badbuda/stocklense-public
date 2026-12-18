"""Offline continuation of a hypothetical HOLD gap using the existing Paper model.

Only injected future-session scenarios. This module has no S3 writer, no
broker, no scheduling and no authority to approve recovery. The initial
projected mark is revalidated from raw source files, then a separately
timestamped pre-open scenario is executed across consecutive sessions.
A passed fixture is not actual market or live runtime qualification.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
import math
import re

import exchange_calendars as xcals
from stocklens import paper as model
from infra.aws import sl64_epoch5_prospective_runtime as runtime
from research import sl13_gap_close_valuation as valuation


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def simulate(directory, anchor, *, preopen_utc, resume_session, scenarios):
    preopen = valuation.utc(preopen_utc)
    projection = valuation.value_gap(directory, anchor, now=preopen,
                                     resume_session=resume_session)
    cal = xcals.get_calendar("XNYS")
    need(bool(scenarios), "NO_RESUME_SCENARIOS")
    days = [s["market"].session_date for s in scenarios]
    expected = [d.date().isoformat() for d in cal.sessions_in_range(resume_session, days[-1])]
    need(days == expected and days[0] == resume_session, "NONCONSECUTIVE_RESUME_SCENARIOS")
    initial = anchor["state"]
    state = deepcopy(initial)
    # Preserve original capital and every trade counter; only hypothetical
    # gap dividends and close marks affect the carried state. Split gaps
    # were rejected by value_gap until the price convention is qualified.
    state["shares"] = dict(projection["shares"])
    state["cash"] = float(projection["projected_cash_usd"])
    state["last_equity"] = float(projection["projected_nav_usd"])
    state["peak_equity"] = max(float(initial["peak_equity"]),
        *(float(r["nav_usd"]) for r in projection["gap_rows"]))
    state["cumulative_dividends"] += sum(float(r["dividend_credit_usd_single_vendor"])
                                        for r in projection["gap_rows"])
    state["last_mark_session"] = projection["gap_rows"][-1]["session"]
    need(state["trade_count"] == initial["trade_count"] and
         state["cumulative_fees"] == initial["cumulative_fees"] and
         state["cumulative_slippage_cost"] == initial["cumulative_slippage_cost"] and
         state["initial_equity"] == initial["initial_equity"],
         "CARRIED_TRADE_HISTORY_CHANGED")
    steps = []
    for i, case in enumerate(scenarios):
        market = case["market"]
        day = market.session_date
        previous = cal.previous_session(day).date().isoformat()
        need(state["last_mark_session"] == previous, "RESUME_PRIOR_MARK_MISSING")
        opening = cal.session_open(day).to_pydatetime()
        closing = cal.session_close(day).to_pydatetime()
        prior_close = cal.session_close(previous).to_pydatetime()
        observed = valuation.utc(case["observed_utc"])
        need(closing+timedelta(minutes=15) <= observed <= closing+timedelta(hours=5),
             "SCENARIO_OUTSIDE_POST_CLOSE_WINDOW")
        signal = case["signal"]
        report = signal["payload"]
        saved = valuation.utc(signal["saved_utc"])
        generated = valuation.utc(report["generated_at_utc"])
        need(signal.get("key") == "signals/"+previous+".json" and
             isinstance(signal.get("version_id"),str) and signal["version_id"] not in ("","null") and
             isinstance(signal.get("sha256"),str) and re.fullmatch("[0-9a-f]{64}",signal["sha256"]) and
             report.get("latest",{}).get("asof_date") == previous and
             report.get("mode") == "SHADOW_ONLY_NO_BROKER_ACTIONS" and
             report.get("execution_plan",{}).get("broker_actions_enabled") is False,
             "INVALID_LAG1_SCENARIO_SIGNAL")
        need(prior_close <= generated <= saved < opening, "SCENARIO_SIGNAL_NOT_PREOPEN")
        if i == 0:
            need(saved <= preopen < opening, "RESUME_SIGNAL_NOT_PINNED_AT_PREFLIGHT")
        # Shape validation alone does not prove actual vendor provenance.
        runtime._quote_payload(market)
        before = deepcopy(state)
        actions = model._apply_corporate_actions(state, market)
        trades = model.rebalance_if_required(state, report, market, False)
        row = model.mark_session(state, report, market, trades, actions, False)
        need(state["initial_equity"] == initial["initial_equity"] and
             state["trade_count"] == before["trade_count"]+len(trades) and
             state["cash"] >= -1e-7 and math.isfinite(state["last_equity"]),
             "SCENARIO_ACCOUNTING_INCONSISTENT")
        steps.append({"session":day,"signal_session":previous,
                      "start_state":before,"end_state":deepcopy(state),
                      "trades":trades,"row":row,
                      "status":"INJECTED_FORWARD_MODEL_SCENARIO_NOT_PAPER"})
    return {"status":"OFFLINE_FORWARD_RESUME_SCENARIOS_COMPLETE",
            "gap_projection":projection,"steps":steps,"final_state":state,
            "original_initial_equity":initial["initial_equity"],
            "historical_receipts_created":False,"actual_vendor_qualified":False,
            "paper_runtime_qualified":False,"recovery_authorized":False,
            "continuous_paper_performance_verified":False,"broker_orders":False}
