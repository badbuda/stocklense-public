"""Offline executable tests of the exact code inserted into the ST handler."""
from datetime import datetime, timezone
import io
import json
import sys
from types import SimpleNamespace
import zipfile

import pytest

from infra.aws import sl11_signal_final_attempt_release as r

DAY = "2026-12-15"
KEY = "signals/" + DAY + ".json"


def clock(hour, minute):
    return datetime(2026, 12, 16, hour, minute, tzinfo=timezone.utc)


def deferred():
    return {"status": "DEFER_VENDOR_NOT_PUBLISHED", "expected_session": DAY,
            "observed_vendor_session": "2026-12-14",
            "market_data_written": False, "broker_actions": False}


def archived(status="STAGED_SIGNAL_ARCHIVED"):
    return {"status": status, "session": DAY, "signal_key": KEY,
            "signal_version_id": "v1", "broker_actions": False}


def invoke(monkeypatch, result, now, *, session=DAY, version="v1", saved=None):
    monkeypatch.setitem(sys.modules, "stocklens.st_signal_retry_policy",
                        SimpleNamespace(deadline_for=lambda day: clock(12, 50)))
    calls = []
    def run(**kwargs):
        calls.append("run")
        return result
    def head(**kwargs):
        assert kwargs == {"Bucket": "st", "Key": KEY}
        calls.append("head")
        return {"VersionId": version, "ContentLength": 100,
                "LastModified": saved or clock(12, 30)}
    env = {"run_scheduled_signal": run, "completed_session_for_scheduled_attempt":
           lambda now: session, "timezone": timezone, "json": json}
    exec(r.WRAPPER, env)
    return lambda: env["_observable_scheduled_signal"](
        now=now, s3=SimpleNamespace(head_object=head), bucket="st"), calls


@pytest.mark.parametrize("hour,minute", [(5, 30), (8, 30), (11, 30), (12, 29)])
def test_early_defer_is_visible_without_readback(monkeypatch, capsys, hour, minute):
    fn, calls = invoke(monkeypatch, deferred(), clock(hour, minute))
    assert fn()["status"] == "DEFER_VENDOR_NOT_PUBLISHED"
    assert calls == ["run"]
    assert "DEFER_VENDOR_NOT_PUBLISHED" in capsys.readouterr().out


@pytest.mark.parametrize("minute", [30, 31, 49])
def test_last_attempt_defer_is_failure(monkeypatch, capsys, minute):
    fn, calls = invoke(monkeypatch, deferred(), clock(12, minute))
    with pytest.raises(RuntimeError, match="FINAL_SCHEDULED_SIGNAL_DEFER"):
        fn()
    assert calls == ["run"]
    assert "ST_SIGNAL_ATTEMPT_FAILED" in capsys.readouterr().out


@pytest.mark.parametrize("hour,minute", [(12, 50), (13, 0)])
def test_after_deadline_never_calls_writer(monkeypatch, hour, minute):
    fn, calls = invoke(monkeypatch, archived(), clock(hour, minute))
    with pytest.raises(RuntimeError, match="SCHEDULED_ATTEMPT_AFTER_DEADLINE"):
        fn()
    assert calls == []


@pytest.mark.parametrize("status", ["STAGED_SIGNAL_ARCHIVED", "STAGED_SIGNAL_ALREADY_ARCHIVED_VERIFIED"])
def test_success_requires_versioned_readback(monkeypatch, capsys, status):
    fn, calls = invoke(monkeypatch, archived(status), clock(12, 30))
    assert fn()["status"] == status
    assert calls == ["run", "head"]
    assert "VERIFIED_VERSION_PRESENT" in capsys.readouterr().out


@pytest.mark.parametrize("version,saved", [("wrong", None), ("v1", clock(12, 51))])
def test_readback_drift_or_late_archive_blocks(monkeypatch, version, saved):
    fn, calls = invoke(monkeypatch, archived(), clock(12, 30), version=version, saved=saved)
    with pytest.raises(RuntimeError, match="SIGNAL_ARCHIVE_READBACK_UNVERIFIED"):
        fn()
    assert calls == ["run", "head"]


def test_holiday_skip(monkeypatch):
    fn, calls = invoke(monkeypatch, {"status": "SKIPPED_XNYS_NONTRADING_DAY",
                                  "broker_actions": False}, clock(12, 30), session=None)
    assert fn()["status"] == "SKIPPED_XNYS_NONTRADING_DAY"
    assert calls == ["run"]


def test_unexpected_or_unsafe_status_blocks(monkeypatch):
    for result in ({"status": "UNKNOWN", "broker_actions": False},
                   {"status": "STAGED_SIGNAL_ARCHIVED", "broker_actions": True}):
        fn, calls = invoke(monkeypatch, result, clock(12, 30))
        with pytest.raises(RuntimeError):
            fn()
        assert calls == ["run"]


def fixture_source():
    return ("def completed_session_for_scheduled_attempt(now):\n    pass\n"
            "def run_scheduled_signal(**kwargs):\n    pass\n"
            "def handler(event, context):\n"
            '    if event.get("mode") == "STAGING_SIGNAL_SCHEDULED":\n'
            + r.OLD + "\n    return None\n").encode()


def test_exact_anchor_only_and_unexpected_source_rejected():
    source = fixture_source()
    patched = r.patch_source(source)
    assert b"return _observable_scheduled_signal(" in patched
    assert b"def run_scheduled_signal(**kwargs):\n    pass" in patched
    with pytest.raises(RuntimeError, match="DEPLOYED_HANDLER_ANCHOR_CHANGED"):
        r.patch_source(patched)


def test_zip_preserves_all_unrelated_members(monkeypatch):
    buf = io.BytesIO()
    policy = b"policy test fixture"
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(r.PIPELINE, fixture_source())
        z.writestr(r.POLICY, policy)
        z.writestr("stocklens/core.py", b"frozen strategy")
    raw = buf.getvalue()
    with pytest.raises(RuntimeError, match="DEPLOYED_ZIP_NOT_PINNED"):
        r.prepare_zip(raw)
    monkeypatch.setattr(r, "BASE_SHA", r.sha256b64(raw))
    monkeypatch.setattr(r, "POLICY_BLOB", r.git_blob(policy))
    with zipfile.ZipFile(io.BytesIO(r.prepare_zip(raw))) as out:
        assert out.read("stocklens/core.py") == b"frozen strategy"
        assert out.read(r.POLICY) == policy
        assert out.read(r.PIPELINE) != fixture_source()
    monkeypatch.setattr(r, "POLICY_BLOB", "wrong")
    with pytest.raises(RuntimeError, match="RETRY_POLICY_CHANGED"):
        r.prepare_zip(raw)


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_zip_rewrite_keeps_original_offsets_and_metadata(monkeypatch, compression):
    buf = io.BytesIO()
    policy = b"verified retry policy"
    entries = {
        "before.py": b"before",
        r.PIPELINE: fixture_source(),
        r.POLICY: policy,
        "stocklens/core.py": bytes(range(256)) * 100,
        "last.py": b"last",
    }
    with zipfile.ZipFile(buf, "w", compression=compression) as z:
        for name, payload in entries.items():
            z.writestr(name, payload)
    raw = buf.getvalue()
    monkeypatch.setattr(r, "BASE_SHA", r.sha256b64(raw))
    monkeypatch.setattr(r, "POLICY_BLOB", r.git_blob(policy))
    patched = r.prepare_zip(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(io.BytesIO(patched)) as dst:
        assert src.testzip() is None and dst.testzip() is None
        assert src.namelist() == dst.namelist()
        assert dst.getinfo("last.py").header_offset != src.getinfo("last.py").header_offset
        for name, payload in entries.items():
            assert src.read(name) == payload
            if name != r.PIPELINE:
                assert dst.read(name) == payload
                assert dst.getinfo(name).CRC == src.getinfo(name).CRC
                assert dst.getinfo(name).compress_type == compression
