"""Read-only accounting and continuity audit for the active modeled ST book."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path

from infra.aws import epoch5_portal_reader as reader
from infra.aws.epoch5_report import observation, write_report
from market_calendar import calendar, latest_completed_contract

ALARMS = ("stocklens-st-epoch5-paper-errors", "stocklens-st-epoch5-continuity-missing")


def check(condition, label):
    if not condition:
        raise ValueError(label)


def money(actual, expected, label):
    check(math.isclose(actual, expected, abs_tol=0.00001, rel_tol=0), label)


def reconcile(paper):
    start, row, end = paper["start_state"], paper["row"], paper["state"]
    cash = start["cash"] + row["dividends_credited_session"]
    shares = dict(start["shares"])
    fees, slippage = start["cumulative_fees"], start["cumulative_slippage_cost"]
    turnover = 0.
    check(row["fee_bps"] == 2 and row["slippage_bps"] == 10, "RECEIPT_COST_POLICY")
    for trade in paper["trades"]:
        side, symbol, qty = trade["side"], trade["symbol"], trade["qty"]
        check(symbol in ("QQQ", "TQQQ") and side in ("BUY", "SELL")
              and type(qty) is int and qty > 0, "TRADE_FIELDS")
        check(trade["execution_session"] == paper["session"] and trade["signal_date"] == row["signal_date"]
              and trade["time_et"] == ("09:31" if side == "SELL" else "09:32"), "TRADE_TIMING")
        sign = 1 if side == "BUY" else -1
        check(trade["fee_bps"] == row["fee_bps"] and trade["slippage_bps"] == row["slippage_bps"],
              "TRADE_COST_POLICY")
        ref = trade["reference_price"]
        check(math.isfinite(ref) and ref > 0, "TRADE_REFERENCE_PRICE")
        money(trade["modeled_fill_price"], ref * (1 + sign * row["slippage_bps"] / 10000), "FILL_DIRECTION")
        gross = qty * trade["modeled_fill_price"]
        turnover += gross
        money(trade["gross_notional"], gross, "TRADE_NOTIONAL")
        fee = gross * row["fee_bps"] / 10000
        money(trade["fee"], fee, "TRADE_FEE")
        cost = qty * abs(trade["modeled_fill_price"] - trade["reference_price"])
        money(trade["modeled_slippage_cost"], cost, "TRADE_SLIPPAGE")
        cash -= sign * gross + fee
        shares[symbol] += sign * qty
        fees += fee
        slippage += cost
    # Split ratios are not stored in these receipts. Any unexplained share move
    # needs raw corporate-action evidence and cannot be inferred from ending shares.
    check(shares == end["shares"] == {"QQQ": row["qqq_shares"], "TQQQ": row["tqqq_shares"]},
          "SHARES_REQUIRE_RECONCILIATION")
    check(row["trade_count_session"] == len(paper["trades"]), "SESSION_TRADE_COUNT")
    money(turnover, row["turnover_notional"], "SESSION_TURNOVER")
    money(cash, row["cash"], "CASH")
    money(cash, end["cash"], "END_CASH")
    money(fees, row["cumulative_fees"], "FEES")
    money(slippage, row["cumulative_slippage_cost"], "SLIPPAGE")
    nav = cash + shares["QQQ"] * row["qqq_close"] + shares["TQQQ"] * row["tqqq_close"]
    money(nav, row["equity"], "NAV")
    money(nav, end["last_equity"], "END_NAV")


def receipt_version(s3, key):
    """Read exact-key inventory using the ST audit role's version-list permission."""
    page = s3.list_object_versions(Bucket=reader.BUCKET, Prefix=key, MaxKeys=2)
    check(page.get("IsTruncated") is False, "INCOMPLETE_VERSION_INVENTORY:" + key)
    versions = [v for v in page.get("Versions", []) if v["Key"] == key]
    check(not any(v["Key"] == key for v in page.get("DeleteMarkers", [])), "RECEIPT_DELETED:" + key)
    if not versions:
        return None
    check(len(versions) == 1 and versions[0]["IsLatest"] is True
          and versions[0].get("VersionId") not in (None, "", "null"), "NON_UNIQUE_OR_CHANGED_RECEIPT:" + key)
    return versions[0]["VersionId"]


def pair_versions(s3, day):
    paper = receipt_version(s3, reader.PREFIX + "sessions/" + day + ".json")
    continuity = receipt_version(s3, reader.PREFIX + "continuity/" + day + ".json")
    missing = [name for name, version in (("paper", paper), ("continuity", continuity)) if version is None]
    check(not missing, "MISSING_VERIFIED_BY_VERSION_INVENTORY:" + day + ":" + ",".join(missing))
    return paper, continuity


def remaining_inventory(s3, days):
    """Metadata only. A later pair cannot restore predecessor verification."""
    rows = []
    for day in days:
        row = {"session": day}
        for field, folder in (("paper", "sessions"), ("continuity", "continuity")):
            try:
                version = receipt_version(s3, reader.PREFIX + folder + "/" + day + ".json")
                row[field] = "ABSENT" if version is None else "PRESENT_UNVERIFIED"
            except Exception:
                # Keep the original failure. Never infer absence from access,
                # version ambiguity, truncation, deletion or transport errors.
                row[field] = "UNKNOWN"
        rows.append(row)
    return rows


def pair_versions_with_diagnostic(s3, day, *, diagnostic_folder, verified_count, prior_payload, later_days=()):
    """Persist only verified prefix metadata, never manufacture a receipt."""
    try:
        return pair_versions(s3, day)
    except ValueError as error:
        prefix = "MISSING_VERIFIED_BY_VERSION_INVENTORY:" + day + ":"
        if diagnostic_folder is not None and str(error).startswith(prefix):
            prior_row = prior_payload["row"] if prior_payload is not None else None
            diagnostic = {
                "status": "BLOCKED_MISSING_RECEIPTS",
                "modeled_paper_only": True,
                "failed_session": day,
                "missing_receipts": str(error)[len(prefix):].split(","),
                "verified_sessions": verified_count,
                "last_verified_session": prior_row["session_date"] if prior_row else None,
                "last_verified_nav_usd": prior_row["equity"] if prior_row else None,
                "current_nav_usd": None,
            }
            later = remaining_inventory(s3, later_days)
            diagnostic["later_sessions_inventory_only"] = later
            print("POST_GAP_INVENTORY_ONLY", json.dumps(later, sort_keys=True))
            folder = Path(diagnostic_folder)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "missing-receipts.json").write_text(
                json.dumps(diagnostic, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        raise


def audit(s3, now, *, report_folder=None, diagnostic_folder=None):
    observations = []
    slot = now.replace(hour=22, minute=0, second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)
    due = latest_completed_contract(slot)["session"]
    cal = calendar()
    sessions = [s.date().isoformat() for s in cal.sessions_in_range(reader.FIRST, due)]
    check(bool(sessions), "NO_DUE_SESSION")
    prior_payload = prior_meta = prior_cont = None
    for verified_count, day in enumerate(sessions):
        prev = cal.previous_session(day).date().isoformat()
        initial_versions = pair_versions_with_diagnostic(
            s3, day, diagnostic_folder=diagnostic_folder,
            verified_count=verified_count, prior_payload=prior_payload,
            later_days=sessions[verified_count + 1:])
        summary = reader.paper(s3, day)
        check(summary and summary["execution_signal"]["session_date"] == prev, "MISSING_PAIR_OR_PRIOR_SIGNAL:" + day)
        p, pm = reader.read(s3, summary["key"], receipt=True, version=summary["version_id"])
        c, cm = reader.read(s3, reader.PREFIX + "continuity/" + day + ".json", receipt=True,
                            version=summary["continuity_version_id"])
        paper_version, continuity_version = pair_versions(s3, day)
        check(initial_versions == (paper_version, continuity_version)
              == (pm["version_id"], cm["version_id"]),
              "CHANGED_RECEIPT_DURING_AUDIT:" + day)
        check(p["prior_paper_sha256"] == (prior_meta and prior_meta["sha256"])
              and p["prior_continuity_sha256"] == c["previous_record_sha256"] == (prior_cont and prior_cont["sha256"]),
              "PREDECESSOR_HASH:" + day)
        if prior_payload is None:
            check(p["start_state"]["cash"] == 100000 and p["start_state"]["shares"] == {"QQQ": 0, "TQQQ": 0},
                  "DEMO_GENESIS")
        else:
            check(prior_payload["state"] == p["start_state"], "STATE_HANDOFF:" + day)
        reconcile(p)
        pin = p["signal"]
        signal, signal_meta = reader.read(s3, pin["key"], version=pin["version_id"])
        check(signal_meta["sha256"] == pin["sha256"], "PINNED_SIGNAL_CHANGED")
        decision = {k: signal[k] for k in ("latest", "previous", "action")}
        decision_bytes = json.dumps(decision, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        print(prev, "PINNED_EXECUTION_SIGNAL", hashlib.sha256(decision_bytes).hexdigest(),
              "window", signal["data_audit"].get("feature_window_sha256"),
              "source", signal_meta["sha256"])
        row = p["row"]
        print(day, "MODELED_ACCOUNTING_AND_PREDECESSOR_VERIFIED",
              "QQQ close", row["qqq_close"], "TQQQ close", row["tqqq_close"],
              "modeled NAV", row["equity"])
        if report_folder is not None:
            observations.append(observation(p, signal, signal_meta, pm, cm))
        prior_payload, prior_meta, prior_cont = p, pm, cm
    if report_folder is not None:
        write_report(observations, report_folder)
    return cal.session_open(sessions[0]).to_pydatetime()


def alarm_coverage(alarms, start, now):
    states = {a["AlarmName"]: a["StateValue"] for a in alarms}
    check(states == dict.fromkeys(ALARMS, "OK"), "ACTIVE_ALARMS_MISSING_OR_NON_OK")
    covered = True
    for alarm in alarms:
        since = alarm.get("StateTransitionedTimestamp")
        stable = isinstance(since, datetime) and since.tzinfo is not None and since <= start <= now
        print(alarm["AlarmName"], "OK since", since, "covers window", stable)
        covered = covered and stable
    return covered


if __name__ == "__main__":
    import boto3
    aws = boto3.Session(region_name="eu-central-1")
    now = datetime.now(timezone.utc)
    window_start = audit(aws.client("s3"), now, report_folder="st-paper-report",
                         diagnostic_folder="st-paper-diagnostic")
    alarms = aws.client("cloudwatch").describe_alarms(AlarmNames=list(ALARMS))["MetricAlarms"]
    print("Alarm coverage from", window_start, "through", now,
          "continuous OK", alarm_coverage(alarms, window_start, now))
