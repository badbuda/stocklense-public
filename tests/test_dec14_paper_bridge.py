import pytest

from research.dec14_paper_bridge import run


def test_monday_receipt_and_same_start_research_attribution():
    r = run()
    assert r["weight_gap_bps"] == pytest.approx(11.69892, abs=0.00001)
    assert r["paper"] == pytest.approx(98583.7259604, abs=0.00001, rel=0)
    assert r["research"] == pytest.approx(98104.9374193, abs=0.00001, rel=0)
    assert sum(r[k] for k in ("policy", "execution_path", "marks")) == pytest.approx(
        r["paper_minus_research_usd"], abs=0.00001, rel=0)
