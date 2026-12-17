"""Read-only prospective gap recovery contract. Never authorizes execution.

Verify immutable anchor and entire missing-session inventory; pin the
next-session lag-1 signal using S3 version and raw SHA; reconstruct a HOLD
valuation from archived daily evidence. A candidate is NOT an approval:
corporate actions still need independent verification, and the runtime,
auditor and portal must explicitly understand a discontinuous segment.
No AWS mutation, no historical Paper receipts, no fabricated trades.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import exchange_calendars as xcals

from infra.aws import sl11_sl13_deployed_readonly as proof
from infra.aws import sl64_epoch5_paper_economic_adapter as adapter
from research import sl13_gap_close_valuation as valuation


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def preflight(s3, directory: Path, *, now, resume_session: str):
    now = valuation.utc(now)
    cal = xcals.get_calendar("XNYS")
    need(cal.is_session(resume_session), "RESUME_NOT_XNYS")
    opening = cal.session_open(resume_session).to_pydatetime()
    prior = cal.previous_session(resume_session).date().isoformat()
    prior_close = cal.session_close(prior).to_pydatetime()
    need(prior_close <= now < opening, "NOT_IN_PROSPECTIVE_PREOPEN_WINDOW")
    need(resume_session > proof.GAP, "RESUME_MUST_FOLLOW_GAP")
    anchor = proof.gap_anchor(s3)
    expected = [d.date().isoformat() for d in
                cal.sessions_in_range(proof.PRIOR, resume_session)[1:-1]]
    need(0 < len(expected) <= 5, "GAP_LENGTH_OUTSIDE_BOUNDED_REVIEW")
    missing = []
    for day in expected:
        for kind in ("sessions", "continuity"):
            key = proof.PREFIX + kind + "/" + day + ".json"
            need(proof.inventory(s3, key) is None,
                 "GAP_NOT_FULLY_ABSENT_REVIEW_EXISTING_RECEIPTS:" + key)
            missing.append(key)
    # Pre-open prospective signal only; never reconstruct a missed historical signal.
    key = "signals/" + prior + ".json"
    version = proof.inventory(s3, key)
    need(version is not None, "NEXT_LAG1_SIGNAL_NOT_PUBLISHED")
    signal = adapter._verified(s3, key)
    need(signal["version_id"] == version and proof.inventory(s3, key) == version,
         "NEXT_SIGNAL_VERSION_CHANGED")
    p = signal["payload"]
    need(p.get("mode") == "SHADOW_ONLY_NO_BROKER_ACTIONS" and
         p.get("execution_plan", {}).get("broker_actions_enabled") is False and
         p.get("latest", {}).get("asof_date") == prior,
         "NEXT_SIGNAL_WRONG_SESSION_OR_MODE")
    generated = valuation.utc(p["generated_at_utc"])
    saved = valuation.utc(signal["saved_utc"])
    need(prior_close <= generated <= saved <= now < opening,
         "NEXT_SIGNAL_NOT_FROZEN_PREOPEN")
    latest = p["latest"]
    weights = [valuation.decimal(latest[n]) for n in ("qqq_weight", "tqqq_weight")]
    need(all(w <= 1 for w in weights) and sum(weights) <= 1,
         "NEXT_SIGNAL_INVALID_WEIGHTS")
    estimate = valuation.value_gap(directory, anchor, now=now,
                                   resume_session=resume_session)
    need([r["session"] for r in estimate["gap_rows"]] == expected,
         "VALUATION_GAP_MISMATCH")
    # Repeat inventory and anchor verification after the longer evidence read.
    need(proof.gap_anchor(s3) == anchor, "ANCHOR_CHANGED_DURING_PREFLIGHT")
    need(all(proof.inventory(s3, k) is None for k in missing),
         "GAP_CHANGED_DURING_PREFLIGHT")
    need(proof.inventory(s3, key) == version, "SIGNAL_CHANGED_DURING_PREFLIGHT")
    plan = {
        "schema": "stocklens-forward-gap-recovery-candidate-v1",
        "book": proof.BOOK,
        "checked_utc": now.isoformat(),
        "resume_session": resume_session,
        "resume_open_utc": opening.isoformat(),
        "anchor_session": proof.PRIOR,
        "anchor_paper_version": anchor["anchor_paper_version"],
        "anchor_paper_sha256": anchor["anchor_paper_sha256"],
        "anchor_continuity_version": anchor["anchor_continuity_version"],
        "anchor_continuity_sha256": anchor["anchor_continuity_sha256"],
        "missing_sessions": expected,
        "missing_receipt_keys": missing,
        "next_signal_key": key,
        "next_signal_version": version,
        "next_signal_sha256": signal["sha256"],
        "next_signal_saved_utc": saved.isoformat(),
        "projection": estimate,
        "policy": "HYPOTHETICAL_HOLD_DURING_GAP_THEN_PROSPECTIVE_LAG1",
        "blocking_requirements": [
            "INDEPENDENT_CORPORATE_ACTION_AND_PRICE_CONVENTION_REVIEW",
            "EXPLICIT_PREOPEN_RECOVERY_APPROVAL",
            "DISCONTINUOUS_SEGMENT_RUNTIME_AUDIT_PORTAL_INTEGRATION",
        ],
        "recovery_authorized": False,
        "aws_writes": False,
        "historical_receipts_created": False,
        "broker_orders": False,
        "current_paper_nav_verified": False,
    }
    canonical = json.dumps(plan, sort_keys=True, separators=(",", ":"),
                           allow_nan=False).encode()
    return {"status": "FORWARD_RECOVERY_CANDIDATE_ONLY_BLOCKED",
            "candidate_sha256": hashlib.sha256(canonical).hexdigest(),
            "candidate": plan}
