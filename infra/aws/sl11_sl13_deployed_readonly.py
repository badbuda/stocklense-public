"""Read-only ST proof: exact deployed Signal wrapper tests and immutable Paper gap anchor.

No invocation, market downloads, AWS writes, or simulated historical fills.
Tests use the exact deployed wrapper and policy with injected dependencies.
Gap anchor is NOT a recovered book or authorization to resume it.
"""
from __future__ import annotations

import ast
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import sys
from types import ModuleType, SimpleNamespace
import urllib.request
import zipfile

ACCOUNT = "634740393398"
REGION = "eu-central-1"
FUNCTION = "stocklens-st-candidate"
SHA = "36LV+2IPhw9E1Ox3vE6znW6095ZQnC1hOCiyrNOEYCc="
BUCKET = "stocklens-st-candidatedata-6jj7i9fxjmfr"
BOOK = "NEW_AWS_INDEPENDENT_STAGING_BOOK_EPOCH5_20261124"
PREFIX = "paper/epochs/" + BOOK + "/"
PRIOR = "2026-12-15"
GAP = "2026-12-16"
SIGNAL = "signals/" + PRIOR + ".json"


def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def qualify(raw):
    need(base64.b64encode(hashlib.sha256(raw).digest()).decode() == SHA,
         "DEPLOYED_PACKAGE_SHA_CHANGED")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        source = z.read("infra/aws/independent_pipeline.py").decode()
        policy_source = z.read("stocklens/st_signal_retry_policy.py").decode()
    tree = ast.parse(source)
    matches = [n for n in tree.body if isinstance(n, ast.FunctionDef)
               and n.name == "_observable_scheduled_signal"]
    need(len(matches) == 1, "EXACT_DEPLOYED_WRAPPER_MISSING")
    wrapper = compile(ast.Module(body=matches, type_ignores=[]),
                      "<deployed-wrapper>", "exec")
    name = "stocklens.st_signal_retry_policy"
    previous = sys.modules.get(name)
    policy = ModuleType(name)
    sys.modules[name] = policy
    try:
        exec(compile(policy_source, "<deployed-policy>", "exec"), policy.__dict__)
        need(policy.deadline_for(PRIOR) == datetime(2026, 12, 16, 12, 50,
                                                    tzinfo=timezone.utc),
             "DEPLOYED_POLICY_DEADLINE_CHANGED")
        passed = []
        def clock(h, m):
            return datetime(2026, 12, 16, h, m, tzinfo=timezone.utc)

        def case(label, when, mode, *, error=None, calls_expected=(),
                 session=PRIOR, wrong_version=False, late=False):
            calls = []
            def run(**kwargs):
                calls.append("run")
                if mode == "stale":
                    verdict = policy.classify(expected_session=PRIOR,
                        vendor_last="2026-12-14", audit_last="2026-12-14",
                        now_utc=when, is_xnys_session=True)
                    return {"status": verdict.status, "expected_session": PRIOR,
                            "observed_vendor_session": verdict.observed_vendor_session,
                            "retry_deadline_utc": verdict.deadline_utc,
                            "market_data_written": False, "broker_actions": False}
                if mode == "holiday":
                    return {"status": "SKIPPED_XNYS_NONTRADING_DAY",
                            "broker_actions": False}
                if mode == "unsafe":
                    return {"status": "STAGED_SIGNAL_ARCHIVED", "broker_actions": True}
                return {"status": mode, "session": PRIOR,
                        "signal_key": SIGNAL, "signal_version_id": "fixture-v1",
                        "broker_actions": False}

            def head(**kwargs):
                calls.append("head")
                need(kwargs == {"Bucket": "fixture", "Key": SIGNAL}, "FIXTURE_KEY")
                return {"VersionId": "wrong" if wrong_version else "fixture-v1",
                        "ContentLength": 100,
                        "LastModified": clock(12, 51) if late else clock(12, 30)}

            env = {"timezone": timezone, "json": json,
                   "completed_session_for_scheduled_attempt": lambda now: session,
                   "run_scheduled_signal": run}
            exec(wrapper, env)
            try:
                out = env["_observable_scheduled_signal"](
                    now=when, s3=SimpleNamespace(head_object=head), bucket="fixture")
            except RuntimeError as exc:
                need(error is not None and error in str(exc),
                     "UNEXPECTED_FIXTURE_EXCEPTION:" + label + ":" + str(exc))
            else:
                need(error is None and out["broker_actions"] is False,
                     "EXPECTED_FIXTURE_FAILURE_NOT_RAISED:" + label)
            need(calls == list(calls_expected), "FIXTURE_CALL_SEQUENCE:" + label)
            passed.append(label)

        for hour in (5, 8, 11):
            case("early_defer_" + str(hour), clock(hour, 30), "stale",
                 calls_expected=("run",))
        case("last_defer_fails", clock(12, 30), "stale",
             error="FINAL_SCHEDULED_SIGNAL_DEFER", calls_expected=("run",))
        case("deadline_prevents_writer", clock(12, 50), "stale",
             error="SCHEDULED_ATTEMPT_AFTER_DEADLINE")
        for mode in ("STAGED_SIGNAL_ARCHIVED", "STAGED_SIGNAL_ALREADY_ARCHIVED_VERIFIED"):
            case(mode, clock(12, 30), mode, calls_expected=("run", "head"))
        case("wrong_version", clock(12, 30), "STAGED_SIGNAL_ARCHIVED",
             error="SIGNAL_ARCHIVE_READBACK_UNVERIFIED",
             calls_expected=("run", "head"), wrong_version=True)
        case("late_archive", clock(12, 30), "STAGED_SIGNAL_ARCHIVED",
             error="SIGNAL_ARCHIVE_READBACK_UNVERIFIED",
             calls_expected=("run", "head"), late=True)
        case("holiday", clock(12, 30), "holiday", session=None, calls_expected=("run",))
        case("unsafe_broker_flag", clock(12, 30), "unsafe",
             error="UNSAFE_SCHEDULED_SIGNAL_RESULT", calls_expected=("run",))
        return {"status": "DEPLOYED_WRAPPER_FIXTURES_PASS", "tests": passed,
                "count": len(passed), "actual_deployed_source": True,
                "injected_dependencies": True, "live_vendor_qualified": False}
    finally:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous


def inventory(s3, key):
    r = s3.list_object_versions(Bucket=BUCKET, Prefix=key, MaxKeys=10)
    need(r.get("IsTruncated") is False, "TRUNCATED_INVENTORY:" + key)
    versions = [v for v in r.get("Versions", []) if v["Key"] == key]
    deletes = [v for v in r.get("DeleteMarkers", []) if v["Key"] == key]
    if not versions and not deletes:
        return None
    need(not deletes and len(versions) == 1 and versions[0]["IsLatest"] is True,
         "AMBIGUOUS_IMMUTABLE_INVENTORY:" + key)
    version = versions[0]["VersionId"]
    need(version not in ("", "null"), "NULL_VERSION")
    return version


def read(s3, key):
    version = inventory(s3, key)
    need(version is not None, "MISSING_ANCHOR:" + key)
    head = s3.head_object(Bucket=BUCKET, Key=key)
    need(head["VersionId"] == version and 0 < head["ContentLength"] <= 2_000_000,
         "ANCHOR_HEAD_MISMATCH:" + key)
    obj = s3.get_object(Bucket=BUCKET, Key=key, VersionId=version)
    raw = obj["Body"].read(2_000_001)
    digest = hashlib.sha256(raw).hexdigest()
    need(obj["VersionId"] == version and len(raw) == head["ContentLength"]
         and head.get("Metadata", {}).get("sha256") == digest,
         "ANCHOR_HASH_MISMATCH:" + key)
    need(inventory(s3, key) == version, "ANCHOR_CHANGED_DURING_READ")
    return json.loads(raw), version, digest


def gap_anchor(s3):
    pk, ck = PREFIX+"sessions/"+PRIOR+".json", PREFIX+"continuity/"+PRIOR+".json"
    p, pv, ph = read(s3, pk)
    c, cv, ch = read(s3, ck)
    ev = c.get("evidence", {})
    need(p["book"] == c["book"] == BOOK and p["session"] == c["session"] == PRIOR
         and p["broker_orders_authorized"] is False and p["broker_fills_observed"] is False
         and c["broker_orders"] is False and c["broker_fills"] is False
         and c["status"] == "MODELLED_RECEIPT_NOT_INDEPENDENTLY_QUALIFIED"
         and ev.get("paper_key") == pk and ev.get("paper_version_id") == pv
         and ev.get("paper_sha256") == ph, "ANCHOR_PAIR_UNVERIFIED")
    state = p["state"]
    need(state["last_mark_session"] == PRIOR
         and set(state["shares"]) == {"QQQ", "TQQQ"}
         and all(type(x) is int and x >= 0 for x in state["shares"].values())
         and math.isfinite(state["cash"]) and state["cash"] >= -1e-7
         and math.isfinite(state["last_equity"]) and state["last_equity"] > 0,
         "ANCHOR_STATE_INVALID")
    gap_keys = [SIGNAL, PREFIX+"sessions/"+GAP+".json",
                PREFIX+"continuity/"+GAP+".json"]
    missing = [k for k in gap_keys if inventory(s3, k) is None]
    need(missing == gap_keys, "GAP_EVIDENCE_CHANGED_REVIEW")
    return {"status": "VERIFIED_LAST_STATE_GAP_STILL_BLOCKED", "book": BOOK,
            "last_verified_session": PRIOR, "missing_session": GAP,
            "missing_keys": missing, "anchor_paper_version": pv,
            "anchor_paper_sha256": ph, "anchor_continuity_version": cv,
            "anchor_continuity_sha256": ch, "state": state,
            "current_nav": None, "recovery_executed": False,
            "historical_fills_invented": False}


def main():
    import boto3
    sdk = boto3.Session(region_name=REGION)
    need(sdk.client("sts").get_caller_identity()["Account"] == ACCOUNT,
         "WRONG_ACCOUNT")
    cfg = sdk.client("lambda").get_function(FunctionName=FUNCTION)
    need(cfg["Configuration"]["CodeSha256"] == SHA
         and cfg["Configuration"]["State"] == "Active"
         and cfg["Configuration"]["LastUpdateStatus"] == "Successful",
         "DEPLOYED_SIGNAL_CONFIG_CHANGED")
    with urllib.request.urlopen(cfg["Code"]["Location"], timeout=90) as f:
        raw = f.read(60_000_001)
    need(len(raw) <= 60_000_000, "PACKAGE_TOO_LARGE")
    print(json.dumps(qualify(raw), sort_keys=True))
    print(json.dumps(gap_anchor(sdk.client("s3")), sort_keys=True))
    print("READ_ONLY_PROOF_COMPLETE_NO_AWS_WRITES_NO_VENDOR_CALLS")


if __name__ == "__main__":
    main()
