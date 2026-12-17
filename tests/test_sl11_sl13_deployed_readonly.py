"""Offline checks for deployed-code qualification and gap preflight."""
import base64
import hashlib
import io
import json
import zipfile

import pytest

from infra.aws import sl11_signal_final_attempt_release as release
from infra.aws import sl11_sl13_deployed_readonly as proof


def test_exact_wrapper_qualification_fixture(monkeypatch):
    # Fixture policy tests the harness, not vendor or deployed package identity.
    policy = """
from datetime import datetime, timezone
from types import SimpleNamespace
def deadline_for(day):
    return datetime(2026, 12, 16, 12, 50, tzinfo=timezone.utc)
def classify(**kw):
    return SimpleNamespace(status="DEFER_VENDOR_NOT_PUBLISHED",
        observed_vendor_session=kw["vendor_last"],
        deadline_utc=deadline_for(kw["expected_session"]).isoformat())
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(release.PIPELINE, release.WRAPPER)
        z.writestr(release.POLICY, policy)
    raw = buf.getvalue()
    with pytest.raises(RuntimeError, match="DEPLOYED_PACKAGE_SHA_CHANGED"):
        proof.qualify(raw)
    monkeypatch.setattr(proof, "SHA", base64.b64encode(hashlib.sha256(raw).digest()).decode())
    out = proof.qualify(raw)
    assert out["count"] == 11
    assert out["live_vendor_qualified"] is False


class S3:
    def __init__(self):
        self.objects = {}
        self.pk = proof.PREFIX + "sessions/" + proof.PRIOR + ".json"
        self.ck = proof.PREFIX + "continuity/" + proof.PRIOR + ".json"
        p = {"book": proof.BOOK, "session": proof.PRIOR,
             "broker_orders_authorized": False, "broker_fills_observed": False,
             "state": {"last_mark_session": proof.PRIOR, "shares": {"QQQ": 100, "TQQQ": 200},
                       "cash": 1000, "last_equity": 97541.98}}
        self.put(self.pk, p)
        self.put(self.ck, {"book": proof.BOOK, "session": proof.PRIOR,
             "broker_orders": False, "broker_fills": False,
             "status": "MODELLED_RECEIPT_NOT_INDEPENDENTLY_QUALIFIED",
             "evidence": {"paper_key": self.pk, "paper_version_id": "v1",
                          "paper_sha256": hashlib.sha256(self.objects[self.pk]).hexdigest()}})

    def put(self, key, obj):
        self.objects[key] = json.dumps(obj).encode()

    def list_object_versions(self, *, Bucket, Prefix, MaxKeys):
        assert Bucket == proof.BUCKET
        return {"IsTruncated": False, "Versions": [
            {"Key": k, "VersionId": "v1", "IsLatest": True}
            for k in self.objects if k.startswith(Prefix)]}

    def head_object(self, *, Bucket, Key):
        raw = self.objects[Key]
        return {"VersionId": "v1", "ContentLength": len(raw),
                "Metadata": {"sha256": hashlib.sha256(raw).hexdigest()}}

    def get_object(self, *, Bucket, Key, VersionId):
        assert VersionId == "v1"
        return {"VersionId": "v1", "Body": io.BytesIO(self.objects[Key])}


def test_verified_anchor_does_not_claim_current_nav():
    result = proof.gap_anchor(S3())
    assert result["state"]["shares"] == {"QQQ": 100, "TQQQ": 200}
    assert result["current_nav"] is None and result["recovery_executed"] is False
    assert len(result["missing_keys"]) == 3


def test_existing_gap_record_requires_review():
    s = S3()
    s.put(proof.PREFIX+"sessions/"+proof.GAP+".json", {})
    with pytest.raises(RuntimeError, match="GAP_EVIDENCE_CHANGED_REVIEW"):
        proof.gap_anchor(s)


def test_continuity_hash_mismatch_blocks():
    s = S3()
    p = json.loads(s.objects[s.pk])
    p["state"]["cash"] += 1
    s.put(s.pk, p)
    with pytest.raises(RuntimeError, match="ANCHOR_PAIR_UNVERIFIED"):
        proof.gap_anchor(s)
