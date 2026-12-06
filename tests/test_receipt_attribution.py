import pytest
from research.receipt_attribution import bridge, load


def test_identity():
    rows = bridge(*load())
    for r in rows:
        assert sum(r[k] for k in ("research", "policy", "execution_path", "marks")) == pytest.approx(r["paper"], abs=1e-7)
    assert rows[-1]["open_policy_orders"] == 8
    assert [rows[-1][k] for k in ("policy", "execution_path", "marks")] == pytest.approx([72.848912,409.974041,18.314301], abs=1e-6)


@pytest.mark.parametrize("table,key,value", [
    (0,"signal_date","2026-11-24"), (0,"cash","nan"), (0,"equity","0"),
    (0,"target_leverage","3"), (0,"qqq_close","1"), (1,"fee","0"),
    (1,"time_et","09:31"), (1,"modeled_slippage_cost","0"), (1,"qty","-1")])
def test_corruption(table, key, value):
    data = load()
    data[table][0][key] = value
    with pytest.raises(ValueError):
        bridge(*data)


def test_duplicate():
    data = load()
    data[1][1] = data[1][0]
    with pytest.raises(ValueError, match="duplicate"):
        bridge(*data)
