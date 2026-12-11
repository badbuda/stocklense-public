"""Reconcile the ledger and carry the December 7 quantity exception forward."""
import json
from pathlib import Path

from paper_rebalance_math import weight_gap
from research import dec07_quote_replay
from research.receipt_attribution import bridge, check, load, match
from stocklens import paper

ROOT = Path(__file__).parent / "reports/epoch5_dec10"
DAYS = ("2026-12-08", "2026-12-09", "2026-12-10")


def run():
    rows, fills, history = load(ROOT)
    previous, previous_fills, _ = load(dec07_quote_replay.ROOT)
    check(rows[:-3] == previous and fills == previous_fills, "prior ledger or fills changed")
    comparison = bridge(rows, fills, history, through=DAYS[-1])
    bars = json.loads((ROOT / "bars.json").read_text())["days"]
    sources = json.loads((dec07_quote_replay.ROOT / "input.json").read_text())["sources"]
    original = previous[-1]
    alternative = dec07_quote_replay.replay(sources)
    states = {}
    for label, fewer, equity in [("receipt", 0, float(original["equity"])),
                                 ("refetch", 1, alternative["replay_equity"])]:
        state = paper.new_state()
        state["shares"] = {s: int(original[s.lower()+"_shares"]) for s in paper.SYMBOLS}
        state["shares"]["TQQQ"] -= fewer
        state["cash"] = equity - sum(n * float(original[s.lower()+"_close"])
                                     for s,n in state["shares"].items())
        states[label] = state
    results = []
    for day, row, compared in zip(DAYS, rows[-3:], comparison[-3:]):
        check(row["session_date"] == day, "date")
        b = bars[day]
        for s in paper.SYMBOLS:
            match(row[s.lower()+"_close"], b["20:59"][s], "closing mark")
        market = paper.SessionMarket(day,b["14:31"],b["14:32"],b["20:59"],{}, {})
        weights = {"QQQ": .861875, "TQQQ": .123125}
        signal = {"latest": {"asof_date":row["signal_date"], "qqq_weight":weights["QQQ"],
                             "tqqq_weight":weights["TQQQ"]}, "action": row["signal_action"]}
        result = dict(compared)
        for label,state in states.items():
            gap = weight_gap(state["shares"],weights,market.prices_0931,
                             paper._portfolio_value(state,market.prices_0931))
            orders = paper.rebalance_if_required(state,signal,market,False)
            nav = paper._portfolio_value(state,market.closes)
            result[label] = dict(gap_bps=gap*10000, orders=len(orders), nav=nav)
        match(row["equity"],result["receipt"]["nav"],"replayed NAV")
        results.append(result)
    return results


if __name__ == "__main__":
    print(json.dumps(run(),indent=2))
