from datetime import datetime, timezone
import io
from pathlib import Path
from types import SimpleNamespace
import zipfile
import stat
import pytest

from infra.aws import sl13_recovery_batch_preflight as b


def cfg(raw):
    return {"FunctionName": b.plan.OLD_FUNCTION, "CodeSha256": b.package.b64sha(raw),
            "State": "Active", "LastUpdateStatus": "Successful",
            "Handler": "infra.aws.sl64_epoch5_lambda.handler", "Runtime": "python3.12",
            "Architectures": ["x86_64"], "Environment": {}, "RevisionId": "r1"}


def lam(raw, *, url="https://bucket.s3.eu-central-1.amazonaws.com/code", drift=False):
    c = cfg(raw)
    return SimpleNamespace(
        get_function=lambda **kw: {"Configuration": c, "Code": {
            "RepositoryType": "S3", "Location": url}},
        get_function_configuration=lambda **kw: {**c, "RevisionId": "r2"} if drift else c)


def test_exact_package_download():
    raw = b"original"
    got, conf = b.get_package(lam(raw), expected_sha=b.package.b64sha(raw), fetch=lambda _: raw)
    assert got == raw and conf["RevisionId"] == "r1"


@pytest.mark.parametrize("url", ["http://x.amazonaws.com/x", "https://evil.example/x",
                                  "https://u@bucket.s3.amazonaws.com/x",
                                  "https://bucket.s3.amazonaws.com:8443/x"])
def test_reject_non_aws_or_unexpected_origin(url):
    raw = b"original"
    with pytest.raises(ValueError, match="UNEXPECTED_CODE_DOWNLOAD_ORIGIN"):
        b.get_package(lam(raw, url=url), expected_sha=b.package.b64sha(raw),
                      fetch=lambda _: pytest.fail("must not fetch"))


@pytest.mark.parametrize("drift, payload, reason", [
    (True, b"original", "ORIGINAL_CONFIG_CHANGED_DURING_DOWNLOAD"),
    (False, b"wrong", "ORIGINAL_CODE_HASH_MISMATCH"),
])
def test_package_race_and_wrong_bytes(drift, payload, reason):
    raw = b"original"
    with pytest.raises(ValueError, match=reason):
        b.get_package(lam(raw, drift=drift), expected_sha=b.package.b64sha(raw),
                      fetch=lambda _: payload)


def zip_bytes(extra=(), *, code=b"x=1\n"):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name in b.package.OVERLAY:
            z.writestr(name, code)
        for name, data in extra:
            z.writestr(name, data)
    return stream.getvalue()


def test_static_packaged_overlay_compiles():
    result = b.inspect_members(zip_bytes())
    assert result["overlay_modules_compiled"] == len(b.package.OVERLAY)
    assert result["runtime_imports_executed"] is False


@pytest.mark.parametrize("name,reason", [
    ("../escape", "UNSAFE_ARCHIVE_MEMBER"),
    ("foo//bar", "UNSAFE_ARCHIVE_MEMBER"),
    ("infra/aws", "ARCHIVE_FILE_DIRECTORY_CONFLICT"),
    ("infra/aws/independent_paper.py", "OLD_ENTRYPOINT_REMAINS")
])
def test_unsafe_zip_rejected(name, reason):
    with pytest.raises(ValueError, match=reason):
        b.inspect_members(zip_bytes([(name,b"x")]))


def test_symlink_rejected():
    z = zipfile.ZipInfo("symlink")
    z.create_system = 3
    z.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError, match="UNSAFE_ARCHIVE_MEMBER"):
        b.inspect_members(zip_bytes([(z, b"/tmp/x")]))


def test_bad_python_rejected():
    with pytest.raises(SyntaxError):
        b.inspect_members(zip_bytes(code=b"not valid $$"))


def test_local_files_no_overwrite(tmp_path):
    dest = tmp_path / "private"
    b.private_dir(dest)
    f = dest / "a"
    b.local_write(f, b"x")
    assert f.read_bytes() == b"x" and stat.S_IMODE(f.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        b.local_write(f, b"y")
    with pytest.raises(FileExistsError):
        b.private_dir(dest)


def test_wrong_account_aborts_before_creating_artifacts(tmp_path):
    clients = {"sts": SimpleNamespace(get_caller_identity=lambda: {"Account": "other"})}
    with pytest.raises(ValueError, match="WRONG_AWS_ACCOUNT"):
        b.batch(clients, repo=tmp_path, output=tmp_path/"out", resume="2026-12-18")
    assert not (tmp_path/"out").exists()


NOW = datetime(2026,12,18,8,tzinfo=timezone.utc)
RESUME = "2026-12-18"


def mock_batch(tmp_path, monkeypatch, *, blocked=False, present=False):
    raw = b"original"
    c = {"sts": SimpleNamespace(get_caller_identity=lambda: {"Account": b.plan.ACCOUNT}),
         "lambda": lam(raw), "s3": object(), "events": object()}
    monkeypatch.setattr(b.plan, "inspect", lambda *a, **kw: {
        "original_code_sha256": b.package.b64sha(raw),
        "original_rules": {b.plan.OLD_WATCHDOG: {"target": "arn:aws:lambda:"+
            b.plan.REGION+":"+b.plan.ACCOUNT+":function:"+b.WATCHDOG}}})
    monkeypatch.setattr(b.package, "build", lambda *a, **kw: (zip_bytes(), {"aws_writes": False}))
    monkeypatch.setattr(b.proof, "gap_anchor", lambda s: {
        "status": "anchor", "last_verified_session": "2026-12-15", "state": {"last_equity": 97541}})
    monkeypatch.setattr(b.proof, "inventory", lambda s,k: (
        "present-v" if present and k.endswith("sessions/2026-12-17.json") else None))
    monkeypatch.setattr(b, "inspect_signal", lambda *a, **kw: {"session": "2026-12-17"})
    monkeypatch.setattr(b.forward, "preflight", lambda *a, **kw: {
        "status": "candidate-not-authorized", "candidate_sha256": "a"*64})
    market = lambda *a, **kw: {"status": "GAP_INPUTS_BLOCKED" if blocked else
                "DAILY_CLOSES_CROSS_CHECKED_ACTIONS_SINGLE_VENDOR", "rows": [1,2,3,4]}
    return b.batch(c, repo=tmp_path, output=tmp_path/"out", resume=RESUME,
                   collect=True, clock=lambda: NOW, fetch=lambda _: raw, market_run=market)


def test_complete_batch_builds_no_approval(tmp_path, monkeypatch):
    r = mock_batch(tmp_path, monkeypatch)
    assert r["status"] == "LOCAL_PREFLIGHT_COMPLETE_NOT_RELEASE_AUTHORIZED"
    assert r["stages"]["gap_inventory"]["all_absent"] is True
    assert len(r["stages"]["gap_inventory"]["rows"]) == 2
    assert r["activation_authorized"] is False and r["aws_writes"] is False
    assert (tmp_path/"out"/"recovery-local.zip").is_file()
    assert (tmp_path/"out"/"candidate-private.json").is_file()


@pytest.mark.parametrize("blocked,present", [(True,False),(False,True)])
def test_independent_stages_keep_package_but_block_candidate(tmp_path, monkeypatch, blocked,present):
    r = mock_batch(tmp_path, monkeypatch, blocked=blocked, present=present)
    assert r["status"] == "LOCAL_PREFLIGHT_PARTIAL_BLOCKED"
    assert (tmp_path/"out"/"recovery-local.zip").is_file()
    assert not (tmp_path/"out"/"candidate-private.json").exists()
    assert "candidate" not in r["stages"]
