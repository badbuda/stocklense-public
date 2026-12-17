"""ST-only verified ZIP patch: observable scheduled outcomes, final defer is failure.

Default inspect makes no AWS writes. Explicit apply changes only candidate
Lambda code, with revision guard and local private rollback ZIP. No schedules,
IAM, PROD, Paper, old receipts, or frozen strategy edits.
"""
from __future__ import annotations

import argparse
import ast
import base64
from copy import copy
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile

ACCOUNT = "634740393398"
REGION = "eu-central-1"
FUNCTION = "stocklens-st-candidate"
BUCKET = "stocklens-st-candidatedata-6jj7i9fxjmfr"
RULE = "stocklens-st-CandidateSignalOnlySchedule-hFNKoXtURUd9"
CRON = "cron(30 5,8,11,12 ? * TUE-SAT *)"
BASE_SHA = "hThsoR3Fk9/uRxZn0xHI6wlHWSR4hTzKXqGbss7PQuI="
PIPELINE = "infra/aws/independent_pipeline.py"
POLICY = "stocklens/st_signal_retry_policy.py"
POLICY_BLOB = "760f18a8ff644597b845de733e74a97666fd26eb"
OLD = """        return run_scheduled_signal(
            now=datetime.now(timezone.utc),
            s3=boto3.client("s3"),
            bucket=os.environ["STOCKLENS_DATA_BUCKET"],
        )"""
NEW = OLD.replace("return run_scheduled_signal(", "return _observable_scheduled_signal(")
WRAPPER = '''
def _observable_scheduled_signal(*, now, s3, bucket):
    """Strict scheduled-only outcome/readback; no change to frozen computation."""
    from datetime import time
    from stocklens.st_signal_retry_policy import deadline_for

    session = completed_session_for_scheduled_attempt(now)
    # Reject late scheduled invocations BEFORE the original writer is called.
    if session is not None and now >= deadline_for(session):
        print(json.dumps({"event": "ST_SIGNAL_ATTEMPT", "session": session,
                          "status": "SCHEDULED_ATTEMPT_AFTER_DEADLINE",
                          "broker_actions": False}), flush=True)
        raise RuntimeError("SCHEDULED_ATTEMPT_AFTER_DEADLINE:" + session)
    try:
        result = run_scheduled_signal(now=now, s3=s3, bucket=bucket)
        if not isinstance(result, dict) or result.get("broker_actions") is not False:
            raise RuntimeError("UNSAFE_SCHEDULED_SIGNAL_RESULT")
        status = result.get("status")
        print(json.dumps({"event": "ST_SIGNAL_ATTEMPT",
                          "session": session, "status": status,
                          "observed_vendor_session": result.get("observed_vendor_session"),
                          "retry_deadline_utc": result.get("retry_deadline_utc"),
                          "broker_actions": False}), flush=True)
        if status == "SKIPPED_XNYS_NONTRADING_DAY" and session is None:
            return result
        if session is None:
            raise RuntimeError("UNEXPECTED_NONTRADING_SIGNAL_RESULT")
        if status == "DEFER_VENDOR_NOT_PUBLISHED":
            if (result.get("expected_session") != session or
                    result.get("market_data_written") is not False):
                raise RuntimeError("INVALID_DEFER_RESULT")
            if now.astimezone(timezone.utc).time() >= time(12, 30):
                raise RuntimeError("FINAL_SCHEDULED_SIGNAL_DEFER:" + session)
            return result
        if status not in ("STAGED_SIGNAL_ARCHIVED",
                          "STAGED_SIGNAL_ALREADY_ARCHIVED_VERIFIED"):
            raise RuntimeError("UNEXPECTED_SCHEDULED_SIGNAL_STATUS")
        key = "signals/" + session + ".json"
        version = result.get("signal_version_id")
        if (result.get("session") != session or result.get("signal_key") != key
                or not isinstance(version, str) or version in ("", "null")):
            raise RuntimeError("SIGNAL_RESULT_IDENTITY_UNVERIFIED")
        head = s3.head_object(Bucket=bucket, Key=key)
        if (head.get("VersionId") != version or head.get("ContentLength", 0) <= 0
                or head["LastModified"] > deadline_for(session)):
            raise RuntimeError("SIGNAL_ARCHIVE_READBACK_UNVERIFIED")
        print(json.dumps({"event": "ST_SIGNAL_READBACK", "session": session,
                          "status": "VERIFIED_VERSION_PRESENT",
                          "broker_actions": False}), flush=True)
        return result
    except Exception as exc:
        # Log type, not arbitrary upstream response bodies or credentials.
        print(json.dumps({"event": "ST_SIGNAL_ATTEMPT_FAILED", "session": session,
                          "error_type": type(exc).__name__,
                          "broker_actions": False}), flush=True)
        raise

'''


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sha256b64(data):
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}".encode() + bytes([0]) + data).hexdigest()


def patch_source(raw):
    source = raw.decode("utf-8")
    tree = ast.parse(source)
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    require({"handler", "run_scheduled_signal", "completed_session_for_scheduled_attempt"}
            <= names, "DEPLOYED_PIPELINE_FUNCTIONS_CHANGED")
    require(source.count(OLD) == 1 and source.count("\ndef handler(event, context):") == 1
            and "_observable_scheduled_signal" not in source,
            "DEPLOYED_HANDLER_ANCHOR_CHANGED")
    result = source.replace(OLD, NEW, 1).replace(
        "\ndef handler(event, context):", "\n" + WRAPPER + "\ndef handler(event, context):", 1)
    ast.parse(result)
    restored = result.replace(NEW, OLD, 1).replace("\n" + WRAPPER + "\ndef handler(event, context):",
                                                   "\ndef handler(event, context):", 1)
    require(restored == source, "PATCH_SCOPE_CHANGED")
    return result.encode("utf-8")


def prepare_zip(raw):
    require(sha256b64(raw) == BASE_SHA, "DEPLOYED_ZIP_NOT_PINNED")
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src:
        names = src.namelist()
        require(len(names) == len(set(names)), "DUPLICATE_ZIP_MEMBERS")
        require(git_blob(src.read(POLICY)) == POLICY_BLOB, "RETRY_POLICY_CHANGED")
        patched = patch_source(src.read(PIPELINE))
        with zipfile.ZipFile(output, "w") as out:
            for info in src.infolist():
                # writestr mutates ZipInfo offsets/CRC/size in place. Never
                # pass the source archive's own metadata object to the writer.
                payload = patched if info.filename == PIPELINE else src.read(info)
                out.writestr(copy(info), payload)
        data = output.getvalue()
        require(len(data) < 49_000_000, "DIRECT_UPDATE_PACKAGE_TOO_LARGE")
        with zipfile.ZipFile(io.BytesIO(data)) as out:
            require(out.namelist() == names, "ZIP_MEMBERS_CHANGED")
            require(out.read(PIPELINE) == patched, "PATCHED_BYTES_CHANGED")
            for name in names:
                if name != PIPELINE:
                    require(out.read(name) == src.read(name), "UNRELATED_MEMBER_CHANGED:" + name)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("inspect", "apply"))
    parser.add_argument("--approve-st-only", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    require(args.mode == "inspect" or (args.approve_st_only and args.backup is not None),
            "EXPLICIT_ST_APPROVAL_AND_PRIVATE_BACKUP_REQUIRED")
    import boto3
    sdk = boto3.Session(region_name=REGION)
    require(sdk.client("sts").get_caller_identity()["Account"] == ACCOUNT, "WRONG_ACCOUNT")
    lam, ev = sdk.client("lambda"), sdk.client("events")
    current = lam.get_function(FunctionName=FUNCTION)
    cfg = current["Configuration"]
    arn = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{FUNCTION}"
    require(cfg["FunctionArn"] == arn and cfg["State"] == "Active"
            and cfg["LastUpdateStatus"] == "Successful"
            and cfg["Handler"] == "infra.aws.independent_pipeline.handler"
            and cfg["CodeSha256"] == BASE_SHA
            and cfg["Environment"]["Variables"]["STOCKLENS_DATA_BUCKET"] == BUCKET,
            "UNEXPECTED_ST_FUNCTION_CONFIG")
    rule = ev.describe_rule(Name=RULE)
    require(rule["State"] == "ENABLED" and rule["ScheduleExpression"] == CRON
            and [t["Arn"] for t in ev.list_targets_by_rule(Rule=RULE)["Targets"]] == [arn],
            "ST_SIGNAL_SCHEDULE_OR_TARGET_CHANGED")
    with urllib.request.urlopen(current["Code"]["Location"], timeout=90) as stream:
        raw = stream.read(60_000_001)
    require(len(raw) <= 60_000_000, "DEPLOYED_ZIP_TOO_LARGE")
    patched = prepare_zip(raw)
    digest = sha256b64(patched)
    print(json.dumps({"status": "ST_SIGNAL_PATCH_INSPECT_PASS",
                      "original_sha": BASE_SHA, "patched_sha": digest,
                      "mode": args.mode, "broker_actions": False}), flush=True)
    if args.mode == "inspect":
        return
    # Exclusive creation: never overwrite a private original package backup.
    import os
    fd = os.open(args.backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as backup:
        backup.write(raw)
    require(sha256b64(args.backup.read_bytes()) == BASE_SHA, "ROLLBACK_BACKUP_MISMATCH")
    updated = lam.update_function_code(FunctionName=FUNCTION, ZipFile=patched,
                                       RevisionId=cfg["RevisionId"], Publish=False)
    require(updated["CodeSha256"] == digest, "UPDATE_SHA_MISMATCH")
    lam.get_waiter("function_updated_v2").wait(FunctionName=FUNCTION)
    verified = lam.get_function_configuration(FunctionName=FUNCTION)
    require(verified["CodeSha256"] == digest and verified["State"] == "Active"
            and verified["LastUpdateStatus"] == "Successful", "UPDATE_READBACK_FAILED")
    print(json.dumps({"status": "ST_SIGNAL_PATCH_DEPLOYED_NOT_RUNTIME_QUALIFIED",
                      "sha": digest, "broker_actions": False}), flush=True)


if __name__ == "__main__":
    main()
