import json

import pytest

from research.epoch5_observed_reconciliation import SNAPSHOT, replay


def test_public_fill_replay_keeps_external_mark_difference_visible():
    result = replay(json.loads(SNAPSHOT.read_text()))
    sessions = result["sessions"]
    assert [s["date"] for s in sessions] == ["2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30"]
    assert all(abs(s["minute_minus_paper_usd"]) < 1e-6 for s in sessions[:3])
    assert sessions[-1]["minute_minus_paper_usd"] == pytest.approx(-4.053955078)
    assert len(result["sales"]) == 3
    assert result["tax_scenario"]["holdings"] == {"QQQ": 135, "TQQQ": 254}
    assert float(result["tax_scenario"]["tax_assessed_ils"]) == pytest.approx(4.8864408943)


def test_public_fill_replay_rejects_changed_minute_open():
    snapshot = json.loads(SNAPSHOT.read_text())
    snapshot["sessions"][-1]["prices"]["TQQQ"]["execution_minute_opens"]["09:31"] += 0.01
    with pytest.raises(ValueError, match="fill"):
        replay(snapshot)
