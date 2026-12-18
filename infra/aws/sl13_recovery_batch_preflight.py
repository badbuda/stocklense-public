"""One read-only CloudShell pass for the prospective ST recovery release.

Build and inspect the exact deployed Paper package locally, check the
original gap and next immutable lag-1 signal, and optionally collect raw
daily market evidence and construct a non-authorizing recovery candidate.
No AWS invocation, AWS writes, credential export, upload, or historical fills.
Use a verified checkout of this branch. The output directory is PRIVATE.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import urllib.parse
import urllib.request
import zipfile

from infra.aws import sl13_recovery_release_plan as plan
from infra.aws import sl13_recovery_package as package
from infra.aws import sl13_forward_recovery_preflight as forward
from infra.aws import sl11_sl13_deployed_readonly as proof
from infra.aws import sl64_epoch5_paper_economic_adapter as adapter
from research import sl13_gap_observed_inputs as observed

WATCHDOG = "stocklens-st-epoch5-continuity-watchdog"


def now_utc():
    return datetime.now(timezone.utc)


def need(ok, code):
    if not ok:
        raise ValueError(code)


def local_write(path, data):
    # Only create new private local files. Never overwrite or follow a symlink.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def json_write(path, value):
    local_write(path, (json.dumps(value, sort_keys=True, indent=2,
                                 allow_nan=False) + "\n").encode())


def private_dir(path):
    path.mkdir(mode=0o700, parents=False, exist_ok=False)
    need(path.is_dir() and not path.is_symlink() and
         stat.S_IMODE(path.stat().st_mode) == 0o700, "PRIVATE_OUTPUT_REQUIRED")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("CODE_URL_REDIRECT_REFUSED")


def download(url):
    try:
        with urllib.request.build_opener(NoRedirect).open(url, timeout=45) as response:
            return response.read(package.MAX_BYTES + 1)
    except Exception:
        # Do not include a presigned S3 URL in errors or reports.
        raise ValueError("AUTHENTICATED_CODE_DOWNLOAD_FAILED") from None


def get_package(lam, *, expected_sha, fetch=download):
    out = lam.get_function(FunctionName=plan.OLD_FUNCTION)
    cfg, code = out["Configuration"], out["Code"]
    need(cfg.get("FunctionName") == plan.OLD_FUNCTION
         and cfg.get("CodeSha256") == expected_sha
         and cfg.get("State") == "Active"
         and cfg.get("LastUpdateStatus") == "Successful",
         "ORIGINAL_PACKAGE_CHANGED")
    need(code.get("RepositoryType") == "S3" and isinstance(code.get("Location"), str),
         "ORIGINAL_CODE_NOT_S3")
    url = code["Location"]
    u = urllib.parse.urlsplit(url)
    need(u.scheme == "https" and u.hostname is not None
         and u.hostname.endswith(".amazonaws.com")
         and u.username is None and u.password is None and u.port in (None, 443),
         "UNEXPECTED_CODE_DOWNLOAD_ORIGIN")
    raw = fetch(url)
    need(isinstance(raw, bytes) and 0 < len(raw) <= package.MAX_BYTES
         and package.b64sha(raw) == expected_sha, "ORIGINAL_CODE_HASH_MISMATCH")
    after = lam.get_function_configuration(FunctionName=plan.OLD_FUNCTION)
    keys = ("FunctionName", "CodeSha256", "State", "LastUpdateStatus", "Handler",
            "Runtime", "Architectures", "Layers", "RevisionId", "Environment")
    need(all(cfg.get(k) == after.get(k) for k in keys),
         "ORIGINAL_CONFIG_CHANGED_DURING_DOWNLOAD")
    return raw, cfg


def inspect_members(raw):
    """Static only: no import, extraction or private source disclosure."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files = set()
        directories = set()
        for x in z.infolist():
            name = x.filename.rstrip("/")
            parts = PurePosixPath(name).parts
            mode = stat.S_IFMT(x.external_attr >> 16) if x.create_system == 3 else 0
            need(bool(name) and name == "/".join(parts)
                 and not name.startswith("/") and "\\" not in name
                 and all(p not in (".", "..") for p in parts)
                 and mode in (0, stat.S_IFREG, stat.S_IFDIR)
                 and (mode != stat.S_IFDIR or x.is_dir())
                 and (mode != stat.S_IFREG or not x.is_dir()),
                 "UNSAFE_ARCHIVE_MEMBER")
            need(name not in files and name not in directories, "DUPLICATE_NORMALIZED_MEMBER")
            (directories if x.is_dir() else files).add(name)
        need(not any(str(p) in files for name in files | directories
                     for p in PurePosixPath(name).parents if str(p) != "."),
             "ARCHIVE_FILE_DIRECTORY_CONFLICT")
        need(set(package.OVERLAY) <= files, "RECOVERY_OVERLAY_ABSENT")
        need(not files & package.REMOVE, "OLD_ENTRYPOINT_REMAINS")
        for name in package.OVERLAY:
            compile(z.read(name), name, "exec")
        return {"checked_members": len(files), "overlay_modules_compiled": len(package.OVERLAY),
                "runtime_imports_executed": False, "native_abi_verified": False}


def inspect_signal(s3, *, resume, now):
    cal = plan.seg.xcals.get_calendar("XNYS")
    prior = cal.previous_session(resume).date().isoformat()
    close = cal.session_close(prior).to_pydatetime()
    opening = cal.session_open(resume).to_pydatetime()
    need(close <= now < opening, "PROSPECTIVE_SIGNAL_WINDOW_NOT_OPEN")
    key = "signals/" + prior + ".json"
    ver = proof.inventory(s3, key)
    need(ver is not None, "NEXT_SIGNAL_NOT_PUBLISHED")
    sig = adapter._verified(s3, key)
    p = sig["payload"]
    need(sig["version_id"] == ver and proof.inventory(s3, key) == ver,
         "NEXT_SIGNAL_VERSION_CHANGED")
    need(p.get("mode") == "SHADOW_ONLY_NO_BROKER_ACTIONS"
         and p.get("execution_plan", {}).get("broker_actions_enabled") is False
         and p.get("latest", {}).get("asof_date") == prior
         and close <= adapter._time(p["generated_at_utc"]) <= sig["saved_utc"] <= now < opening,
         "NEXT_SIGNAL_NOT_VALID_PREOPEN")
    return {"session": prior, "saved_utc": sig["saved_utc"].isoformat(),
            "version_id": ver, "sha256": sig["sha256"], "broker_orders": False}


def batch(clients, *, repo, output, resume, collect=False, clock=now_utc,
          fetch=download, market_run=observed.run):
    """Each stage independent where safe; account mismatch aborts all reads."""
    need(clients["sts"].get_caller_identity().get("Account") == plan.ACCOUNT,
         "WRONG_AWS_ACCOUNT")
    private_dir(output)
    stages, errors = {}, {}
    def step(name, work):
        try:
            stages[name] = work()
            return stages[name]
        except Exception as exc:
            # Internal ValueError labels are safe; AWS and external exception
            # messages can contain private URLs, headers or configuration.
            detail = str(exc)
            errors[name] = {"type": type(exc).__name__,
                            "reason": detail if isinstance(exc, ValueError)
                            and detail.replace("_", "").isalnum() and len(detail) < 120
                            else "SEE_PRIVATE_OPERATOR_DIAGNOSTIC"}
            return None

    def topology():
        out = plan.inspect(clients, resume=resume, now=clock())
        expected = "arn:aws:lambda:" + plan.REGION + ":" + plan.ACCOUNT + ":function:" + WATCHDOG
        need(out["original_rules"][plan.OLD_WATCHDOG]["target"] == expected,
             "ORIGINAL_WATCHDOG_TARGET_DRIFT")
        return out

    top = step("topology", topology)

    def build():
        raw, cfg = get_package(clients["lambda"], expected_sha=top["original_code_sha256"], fetch=fetch)
        pkg, report = package.build(raw, config=cfg, repo=repo)
        static = inspect_members(pkg)
        # Validate actual original Lambda runtime, architecture and no layers.
        # Do NOT fabricate an S3 object version or produce a deployable template.
        need(cfg.get("Runtime") in ("python3.12", "python3.13")
             and cfg.get("Architectures") in (["x86_64"], ["arm64"])
             and not cfg.get("Layers"), "ORIGINAL_RUNTIME_REQUIRES_REVIEW")
        local_write(output / "recovery-local.zip", pkg)
        return {**report, **static, "runtime": cfg["Runtime"],
                "architecture": cfg["Architectures"][0],
                "local_file": "recovery-local.zip",
                "artifact_key_for_future_review_only":
                    "deployment/recovery/" + hashlib.sha256(pkg).hexdigest() + ".zip",
                "artifact_uploaded": False, "dark_runtime_smoke_proven": False}

    if top is not None:
        step("package", build)
    else:
        errors["package"] = {"reason": "TOPOLOGY_NOT_VERIFIED"}

    def anchor():
        a = proof.gap_anchor(clients["s3"])
        # Report only the anchor valuation, never expose holdings/keys publicly.
        return {"status": a["status"], "session": a["last_verified_session"],
                "last_verified_nav": a["state"]["last_equity"], "current_nav": None}

    step("anchor", anchor)

    def gap_inventory():
        cal = plan.seg.xcals.get_calendar("XNYS")
        days = [d.date().isoformat() for d in cal.sessions_in_range(proof.PRIOR, resume)[1:-1]]
        need(0 < len(days) <= 5, "GAP_LENGTH_OUTSIDE_BOUNDED_REVIEW")
        need(clock() < cal.session_open(resume).to_pydatetime(), "RESUME_OPEN_ALREADY_PASSED")
        rows = []
        for day in days:
            need(cal.session_close(day).to_pydatetime() <= clock(), "GAP_DAY_NOT_COMPLETED")
            row = {"session": day}
            for kind in ("sessions", "continuity"):
                version = proof.inventory(clients["s3"], proof.PREFIX + kind + "/" + day + ".json")
                row[kind] = "ABSENT" if version is None else "PRESENT_REVIEW_REQUIRED"
            rows.append(row)
        return {"rows": rows, "all_absent": all(
            row[k] == "ABSENT" for row in rows for k in ("sessions", "continuity"))}

    gap = step("gap_inventory", gap_inventory)
    if gap is not None and not gap["all_absent"]:
        errors["gap_inventory"] = {"reason": "GAP_RECEIPTS_PRESENT_REVIEW_REQUIRED"}
    step("next_signal", lambda: inspect_signal(clients["s3"], resume=resume, now=clock()))
    if collect:
        directory = output / "gap_market"
        private_dir(directory)
        def collect_market():
            out = market_run(directory, now=clock())
            need(out["status"] == "DAILY_CLOSES_CROSS_CHECKED_ACTIONS_SINGLE_VENDOR",
                 "GAP_MARKET_EVIDENCE_BLOCKED")
            return {"status": out["status"], "rows": len(out["rows"]),
                    "corporate_action_independent_verification": False}
        market = step("market", collect_market)
        if (market is not None and "next_signal" in stages and "anchor" in stages
                and gap is not None and gap["all_absent"]):
            def candidate():
                out = forward.preflight(clients["s3"], directory, now=clock(), resume_session=resume)
                json_write(output / "candidate-private.json", out)
                return {"status": out["status"], "candidate_sha256": out["candidate_sha256"],
                        "recovery_authorized": False}
            step("candidate", candidate)
    report = {"status": "LOCAL_PREFLIGHT_PARTIAL_BLOCKED" if errors else
              "LOCAL_PREFLIGHT_COMPLETE_NOT_RELEASE_AUTHORIZED",
              "resume_session": resume, "stages": stages, "errors": errors,
              "market_collection_requested": collect, "aws_writes": False,
              "lambda_invocations": False, "broker_orders": False,
              "activation_authorized": False, "current_paper_nav_verified": False}
    json_write(output / "preflight-report.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--resume", required=True, help="future XNYS session, YYYY-MM-DD")
    p.add_argument("--output", type=Path, required=True, help="new private local directory")
    p.add_argument("--collect-market", action="store_true")
    args = p.parse_args()
    # All raw market artifacts, including library-created files, private by default.
    os.umask(0o077)
    import boto3
    sdk = boto3.Session(region_name=plan.REGION)
    clients = {k: sdk.client(k) for k in ("sts", "s3", "lambda", "events")}
    report = batch(clients, repo=Path(__file__).resolve().parents[2],
                   output=args.output, resume=args.resume, collect=args.collect_market)
    print(json.dumps(report, sort_keys=True))
    return 2 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
