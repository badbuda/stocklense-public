import json
from pathlib import Path

import pytest

from experiment_quality import build_experiment_quality
from qc_daily_parity import frozen_reference_integrity


@pytest.mark.parametrize("value, expected", [("PASS", True), ({"status": "PASS"}, True), ("FAIL", False), (None, False)])
def test_reference_gate_reads_both_artifact_shapes(tmp_path, monkeypatch, value, expected):
    monkeypatch.chdir(tmp_path)
    history = Path("shadow_history")
    history.mkdir()
    (history / "qc_daily_parity.json").write_text(json.dumps({"reference_integrity": value}))
    result = build_experiment_quality()
    assert result["gates"]["qc_reference_integrity"] is expected
    assert result["status"] == "LIMITED"


def test_pinned_transition_content_is_checked():
    ref = json.loads((Path(__file__).resolve().parents[1] / "governance/qc_724_leverage_transitions.json").read_text())
    assert frozen_reference_integrity(ref)
    ref["transitions"].pop()
    assert not frozen_reference_integrity(ref)
