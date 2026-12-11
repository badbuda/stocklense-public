import pytest
from research.dec10_continuity import run


def test_carry_forward_preserves_distinct_lots_through_three_quiet_sessions():
    rows = run()
    assert [r["refetch"]["orders"] for r in rows] == [0, 0, 0]
    deltas = [r["refetch"]["nav"] - r["paper"] for r in rows]
    assert deltas == pytest.approx([-5.133409, -6.043409, -1.263410],abs=.00001)
    assert rows[-1]["research"] == pytest.approx(98296.615703,abs=.00001)
