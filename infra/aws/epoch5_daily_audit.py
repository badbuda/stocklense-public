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
    # Legacy hash-only receipts cannot prove action amounts. For newer receipts
    # bind the ex-date credit and split-adjusted holdings to selected inputs.
    evidence = paper.get("market_evidence") or {}
    if "selected_quote_snapshot" in evidence:
        from infra.aws import sl64_epoch5_prospective_runtime as runtime
        runtime.verify_receipt_quote_snapshot(paper, paper["session"])
        shares = runtime.snapshot_actions(paper, evidence["selected_quote_snapshot"])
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
    # No split inference from ending holdings. Only full archived selected
    # snapshots permit a split-adjusted share transition.
    check(shares == end["shares"] == {"QQQ": row["qqq_shares"], "TQQQ": row["tqqq_shares"]},
          "SHARES_REQUIRE_RECONCILIATION")
    check(row["trade_count_session"] == len(paper["trades"]), "SESSION_TRADE_COUNT")
    money(turnover, row["turnover_notional"], "SESSION_TURNOVER")
    money(cash, row["cash"], "CASH")
    money(cash, end["cash"], "END_CASH")
    money(fees, row["cumulative_fees"], "FEES")
    money(slippage, row["cumulative_slippage_cost"], "SLIPPAGE")
    money(fees, end["cumulative_fees"], "END_FEES")
    money(slippage, end["cumulative_slippage_cost"], "END_SLIPPAGE")
    cumulative = start["cumulative_dividends"] + row["dividends_credited_session"]
    check(row["dividends_credited_session"] >= 0, "NEGATIVE_CASH_DISTRIBUTION")
    money(cumulative, row["cumulative_dividends"], "DIVIDEND_TOTAL")
    money(cumulative, end["cumulative_dividends"], "END_DIVIDEND_TOTAL")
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


def dependency_snapshot(s3, day):
    """Only describe existing inputs. Do not infer historical invocation state."""
    cal = calendar()
    prior = cal.previous_session(day).date().isoformat()
    result = {"session": day, "signal_session": prior}
    key = "signals/" + prior + ".json"
    try:
        current_only = False
        try:
            version = receipt_version(s3, key)
        except Exception as err:
            code = str(getattr(err, "response", {}).get("Error", {}).get("Code", ""))
            if code not in ("403", "AccessDenied"):
                raise
            # Separate current-key evidence from historical inventory. The portal
            # reader returns None only after a complete exact-prefix listing.
            result["signal_inventory"] = "DENIED"
            current_only = True
            current = reader.read(s3, key)
            version = None if current is None else current[1]["version_id"]
        if version is None and current_only:
            status = "NO_CURRENT_KEY"
        elif version is None:
            status = "ABSENT"
        else:
            doc, meta = reader.read(s3, key, version=version)
            start = cal.session_close(prior).to_pydatetime()
            end = cal.session_open(day).to_pydatetime()
            generated, saved = (datetime.fromisoformat(v.replace("Z", "+00:00"))
                                for v in (doc["generated_at_utc"], meta["saved_at_utc"]))
            valid = (doc.get("mode") == "SHADOW_ONLY_NO_BROKER_ACTIONS"
                     and doc["execution_plan"]["broker_actions_enabled"] is False
                     and doc["latest"]["asof_date"] == prior
                     and start <= generated <= saved < end)
            status = "PINNED_PREOPEN" if valid else "INVALID_OR_LATE"
            if current_only:
                latest = reader.read(s3, key)
                if not latest or latest[1]["version_id"] != version:
                    status = "UNKNOWN"
                elif valid:
                    status = "CURRENT_PREOPEN_ONLY"
            elif receipt_version(s3, key) != version:
                status = "UNKNOWN"
    except Exception:
        status = "UNKNOWN"
    result["signal"] = status
    if day != reader.FIRST:
        result["previous_pair_inventory"] = remaining_inventory(s3, [prior])[0]
    return result


def writer_counts(cw, day):
    """Count EOD Lambda metrics only. No datapoints never means zero."""
    start = datetime.fromisoformat(day + "T21:00:00+00:00")
    result = {}
    for metric in ("Invocations", "Errors", "Throttles"):
        try:
            response = cw.get_metric_statistics(
                Namespace="AWS/Lambda", MetricName=metric, Period=3600,
                StartTime=start, EndTime=start + timedelta(hours=1), Statistics=["Sum"],
                Dimensions=[{"Name": "FunctionName", "Value": "stocklens-st-epoch5-paper-dark"}])
            points = response["Datapoints"]
            result[metric] = "NO_DATA"
            if points:
                check(len(points) == 1 and points[0]["Timestamp"] == start, "METRIC_WINDOW")
                n = points[0]["Sum"]
                check(type(n) in (int, float) and math.isfinite(n) and n >= 0 and int(n) == n,
                      "METRIC_COUNT")
                result[metric] = int(n)
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            result[metric] = "DENIED" if code in ("AccessDenied", "AccessDeniedException") else "UNKNOWN"
    return result


def gap_evidence(s3, cw, days):
    # Keep the first missing session (root candidate) even for long gaps.
    # Bound extra dependency queries to five total, without duplicate days.
    evidence = []
    selected = [days[0], *days[-4:]] if len(days) > 5 else days
    for day in selected:
        try:
            row = dependency_snapshot(s3, day)
            row["writer_21_to_22_utc"] = writer_counts(cw, day)
        except Exception:
            row = {"session": day, "diagnostic": "UNKNOWN"}
        evidence.append(row)
    print("GAP_INPUTS_READ_ONLY", json.dumps(evidence, sort_keys=True))
    return evidence


def pair_versions_with_diagnostic(s3, day, *, diagnostic_folder, verified_count, prior_payload, later_days=(), cw=None):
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
            if cw is not None:
                diagnostic["gap_inputs"] = gap_evidence(s3, cw, [day, *later_days])
            later = remaining_inventory(s3, later_days)
            diagnostic["later_sessions_inventory_only"] = later
            print("POST_GAP_INVENTORY_ONLY", json.dumps(later, sort_keys=True))
            folder = Path(diagnostic_folder)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "missing-receipts.json").write_text(
                json.dumps(diagnostic, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        raise


def audit(s3, now, *, report_folder=None, diagnostic_folder=None, cw=None):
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
            later_days=sessions[verified_count + 1:], cw=cw)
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


def live_diagnostic(s3, cw, now):
    """Even a broken ledger must not suppress the current active alarms.
    The pending window is informational and never extends audit coverage.
    """
    result = {"alarms": dict.fromkeys(ALARMS, "UNKNOWN")}
    try:
        alarms = cw.describe_alarms(AlarmNames=list(ALARMS))["MetricAlarms"]
        for name in ALARMS:
            matches = [item for item in alarms if item.get("AlarmName") == name]
            if len(matches) == 1:
                item = matches[0]
                state = item.get("StateValue")
                since = item.get("StateTransitionedTimestamp")
                if state in ("OK", "ALARM", "INSUFFICIENT_DATA"):
                    result["alarms"][name] = {
                        "state": state, "transition": since.isoformat()
                        if isinstance(since, datetime) and since.tzinfo else None}
    except Exception:
        result["alarm_read"] = "UNAVAILABLE"
    try:
        cal = calendar()
        now = now.astimezone(timezone.utc)
        day = now.date().isoformat()
        cutoff = now.replace(hour=22, minute=0, second=0, microsecond=0)
        if cal.is_session(day) and cal.session_close(day).to_pydatetime() <= now:
            if now < cutoff:
                result["pending_not_due"] = {
                    "deadline_utc": cutoff.isoformat(),
                    "inventory_only": remaining_inventory(s3, [day])[0],
                    "dependencies": dependency_snapshot(s3, day)}
            following = cal.next_session(day).date().isoformat()
            # Check availability for the next session, never infer a trade.
            result["next_session_inputs_only"] = dependency_snapshot(s3, following)
        elif not cal.is_session(day):
            # Weekend/holiday: the next trading session still depends on the
            # latest completed exchange session. Do not wait for its close.
            completed = latest_completed_contract(now)["session"]
            following = cal.next_session(completed).date().isoformat()
            result["next_session_inputs_only"] = dependency_snapshot(s3, following)
        elif now < cal.session_open(day).to_pydatetime():
            result["next_session_inputs_only"] = dependency_snapshot(s3, day)
    except Exception:
        result["session_read"] = "UNAVAILABLE"
    return result


if __name__ == "__main__":
    import boto3
    aws = boto3.Session(region_name="eu-central-1")
    now = datetime.now(timezone.utc)
    snapshot = live_diagnostic(aws.client("s3"), aws.client("cloudwatch"), now)
    print("ACTIVE_ST_INFORMATION_ONLY", json.dumps(snapshot, sort_keys=True))
    window_start = audit(aws.client("s3"), now, report_folder="st-paper-report",
                         diagnostic_folder="st-paper-diagnostic", cw=aws.client("cloudwatch"))
    alarms = aws.client("cloudwatch").describe_alarms(AlarmNames=list(ALARMS))["MetricAlarms"]
    print("Alarm coverage from", window_start, "through", now,
          "continuous OK", alarm_coverage(alarms, window_start, now))
