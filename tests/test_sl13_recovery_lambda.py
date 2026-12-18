"""Entry gates and read-only dashboard API; no AWS invocation."""
from datetime import datetime, timezone
import json

import pytest

from infra.aws import sl13_recovery_lambda as l


def clock(day,hour,minute=0):
    return datetime.fromisoformat(f"{day}T{hour:02d}:{minute:02d}:00+00:00")


def configure(monkeypatch):
    monkeypatch.setenv("STOCKLENS_DATA_BUCKET",l.segment.proof.BUCKET)
    monkeypatch.setenv("STOCKLENS_RECOVERY_RESUME_SESSION","2026-12-18")


def test_writer_disabled_and_event_dates_rejected(monkeypatch):
    configure(monkeypatch)
    monkeypatch.delenv("STOCKLENS_RECOVERY_WRITER_ENABLED",raising=False)
    with pytest.raises(RuntimeError,match="RECOVERY_WRITER_DISABLED"):
        l.writer({"mode":l.WRITE_MODE},None)
    with pytest.raises(RuntimeError,match="RECOVERY_WRITER_UNKNOWN_EVENT"):
        l.writer({"mode":l.WRITE_MODE,"date":"2026-12-16"},None)


def test_wrong_bucket_blocks_before_client(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("STOCKLENS_DATA_BUCKET","prod-example")
    with pytest.raises(RuntimeError,match="RECOVERY_NOT_ST_BUCKET"):
        l.audit({"mode":l.READ_MODE},None)


@pytest.mark.parametrize("now,expected",[
    (clock("2026-12-18",21,59),None),
    (clock("2026-12-18",22),"2026-12-18"),
    (clock("2026-12-20",23),"2026-12-18"),
    (clock("2026-12-21",21,59),"2026-12-18"),
    (clock("2026-12-21",22),"2026-12-21"),
])
def test_due_slot_and_weekend(now,expected):
    assert l.due_session(now,"2026-12-18")==expected


def event():
    return {"routeKey":"GET /v1/staging-recovery-segment",
            "requestContext":{"authorizer":{"jwt":{"claims":{"sub":"fixture"}}}}}


def test_portal_needs_jwt_and_never_exposes_failure(monkeypatch):
    assert l.private_portal({"routeKey":"GET /v1/staging-recovery-segment"},None)["statusCode"]==403
    def fail(*args):
        raise RuntimeError("private source exception")
    monkeypatch.setattr(l,"audit",fail)
    response=l.private_portal(event(),None)
    assert response["statusCode"]==503
    assert json.loads(response["body"])["current_nav_usd"] is None
    assert "private source exception" not in response["body"]


def test_portal_passes_gap_aware_read_model(monkeypatch):
    expected={"current_nav_usd":None,"last_verified_segment_nav_usd":97541.98,
              "continuous_paper_performance_verified":False,"broker_orders":False}
    monkeypatch.setattr(l,"audit",lambda *a:expected)
    response=l.private_portal(event(),None)
    assert response["statusCode"]==200
    assert json.loads(response["body"])==expected
