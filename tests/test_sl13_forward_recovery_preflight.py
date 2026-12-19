"""Injected preflight scenarios. No AWS credentials or historical writes."""
from datetime import datetime, timezone
from copy import deepcopy
from decimal import Decimal

import pytest

from infra.aws import sl13_forward_recovery_preflight as p


def clock(day, hour, minute=0):
    return datetime.fromisoformat(f"2026-12-{day:02d}T{hour:02d}:{minute:02d}:00+00:00")


def fixture(monkeypatch):
    anchor = {"anchor_paper_version":"p1","anchor_paper_sha256":"a"*64,
              "anchor_continuity_version":"c1","anchor_continuity_sha256":"b"*64}
    key = "signals/2026-12-17.json"
    inventory = {key:"s1"}
    signal = {"version_id":"s1","sha256":"c"*64,"saved_utc":clock(18,5,30),
              "payload":{"mode":"SHADOW_ONLY_NO_BROKER_ACTIONS",
                         "execution_plan":{"broker_actions_enabled":False},
                         "generated_at_utc":clock(18,5,29).isoformat(),
                         "latest":{"asof_date":"2026-12-17","qqq_weight":0.861875,
                                   "tqqq_weight":0.123125}}}
    monkeypatch.setattr(p.proof,"gap_anchor",lambda s3:deepcopy(anchor))
    monkeypatch.setattr(p.proof,"inventory",lambda s3,key:inventory.get(key))
    monkeypatch.setattr(p.adapter,"_verified",lambda s3,key:deepcopy(signal))
    monkeypatch.setattr(p.valuation,"value_gap",lambda *a,**kw:{
        "gap_rows":[{"session":"2026-12-16"},{"session":"2026-12-17"}],
        "recovery_authorized":False})
    return anchor,inventory,signal


def run(tmp, now=None):
    return p.preflight(object(),tmp,now=now or clock(18,12),resume_session="2026-12-18")


def test_candidate_pins_both_gap_days_and_never_authorizes(monkeypatch,tmp_path):
    fixture(monkeypatch)
    result=run(tmp_path)
    assert result==run(tmp_path)
    assert result["status"]=="FORWARD_RECOVERY_CANDIDATE_ONLY_BLOCKED"
    c=result["candidate"]
    assert c["missing_sessions"]==["2026-12-16","2026-12-17"]
    assert len(c["missing_receipt_keys"])==4
    assert c["next_signal_version"]=="s1"
    assert c["anchor_paper_version"]=="p1"
    assert c["recovery_authorized"] is False
    assert c["aws_writes"] is False
    assert len(result["candidate_sha256"])==64


@pytest.mark.parametrize("now",[clock(17,20),clock(18,14,30)])
def test_outside_preopen_blocks(monkeypatch,tmp_path,now):
    fixture(monkeypatch)
    with pytest.raises(ValueError,match="NOT_IN_PROSPECTIVE_PREOPEN_WINDOW"):
        run(tmp_path,now)


def test_partial_receipt_never_treated_as_absent(monkeypatch,tmp_path):
    _,inventory,_=fixture(monkeypatch)
    inventory[p.proof.PREFIX+"sessions/2026-12-17.json"]="existing"
    with pytest.raises(ValueError,match="GAP_NOT_FULLY_ABSENT"):
        run(tmp_path)


def test_missing_next_signal_blocks(monkeypatch,tmp_path):
    _,inventory,_=fixture(monkeypatch)
    inventory.clear()
    with pytest.raises(ValueError,match="NEXT_LAG1_SIGNAL_NOT_PUBLISHED"):
        run(tmp_path)


def test_late_next_signal_blocks(monkeypatch,tmp_path):
    _,_,signal=fixture(monkeypatch)
    signal["saved_utc"]=clock(18,14,30)
    with pytest.raises(ValueError,match="NEXT_SIGNAL_NOT_FROZEN_PREOPEN"):
        run(tmp_path)


def test_wrong_signal_date_blocks(monkeypatch,tmp_path):
    _,_,signal=fixture(monkeypatch)
    signal["payload"]["latest"]["asof_date"]="2026-12-16"
    with pytest.raises(ValueError,match="NEXT_SIGNAL_WRONG_SESSION_OR_MODE"):
        run(tmp_path)


def test_invalid_weight_blocks(monkeypatch,tmp_path):
    _,_,signal=fixture(monkeypatch)
    signal["payload"]["latest"]["qqq_weight"]=1.0
    with pytest.raises(ValueError,match="NEXT_SIGNAL_INVALID_WEIGHTS"):
        run(tmp_path)


def test_anchor_drift_during_read_blocks(monkeypatch,tmp_path):
    anchor,_,_=fixture(monkeypatch)
    second=deepcopy(anchor)
    second["anchor_paper_sha256"]="f"*64
    values=iter([anchor,second])
    monkeypatch.setattr(p.proof,"gap_anchor",lambda s3:next(values))
    with pytest.raises(ValueError,match="ANCHOR_CHANGED_DURING_PREFLIGHT"):
        run(tmp_path)


def test_signal_version_drift_blocks(monkeypatch,tmp_path):
    _,inventory,_=fixture(monkeypatch)
    def changed(*a,**kw):
        inventory["signals/2026-12-17.json"]="s2"
        return {"gap_rows":[{"session":"2026-12-16"},{"session":"2026-12-17"}]}
    monkeypatch.setattr(p.valuation,"value_gap",changed)
    with pytest.raises(ValueError,match="SIGNAL_CHANGED_DURING_PREFLIGHT"):
        run(tmp_path)
