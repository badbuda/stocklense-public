"""Reproduce the five-session study: python -m research.epoch5_execution_bridge"""
import json
from decimal import Decimal
from math import isclose
from pathlib import Path

from observed_etf_two_question_audit import _run
from stocklens import paper
from stocklens.tax_research import TaxBook


def main():
    sessions = json.loads((Path(__file__).parent / "reports/epoch5_20261201/observations.json").read_text())["sessions"]
    states = {mode: paper.new_state() for mode in ("daily", "minute")}
    research_rows, nasdaq_rows, results = [], [], []
    previous_day = "2026-11-23"
    tax = TaxBook()
    for i, item in enumerate(sessions):
        day = item["date"]
        pub = item["public_paper"]
        signal = pub["execution_signal"]
        assert signal["session_date"] == previous_day and signal["target_leverage"] == 1.25
        assert signal["action"] == "NO_CHANGE"
        previous_day = day
        daily = item["daily_nasdaq"]
        opens = {s: bar["open"] for s, bar in daily.items()}
        closes = {s: bar["close"] for s, bar in daily.items()}
        target = {"latest": {"asof_date": signal["session_date"], "qqq_weight": .861875,
                             "tqqq_weight": .123125}, "action": signal["action"]}
        result = {"day": day, "published": pub["equity"]}
        for mode, state in states.items():
            p31, p32 = ((item["minute_open_0931"], item["minute_open_0932"])
                        if mode == "minute" else (opens, opens))
            market = paper.SessionMarket(day, p31, p32, closes, {}, {})
            trades = paper.rebalance_if_required(state, target, market, i == 0)
            result[mode + "_at_nasdaq_close"] = paper._portfolio_value(state, closes)
            result[mode + "_trades_to_date"] = state["trade_count"]
            if mode == "minute":
                assert len(trades) == len(pub["trades"])
                for t, archived in zip(trades, pub["trades"]):
                    assert all(t[k] == archived[k] for k in ("symbol", "qty", "time_et", "side"))
                    assert isclose(t["modeled_fill_price"], archived["modeled_fill_price"], rel_tol=0, abs_tol=1e-7)
                    price = Decimal(str(archived["modeled_fill_price"]))
                    fee = price * t["qty"] * Decimal("0.0002")
                    method = tax.buy if t["side"] == "BUY" else tax.sell
                    method(day, t["symbol"], t["qty"], price, fee, item["fx"])
                assert state["shares"] == {s: pub[s.lower() + "_shares"] for s in opens}
                for k in ("cash", "cumulative_fees", "cumulative_slippage_cost"):
                    assert isclose(state[k], pub[k], rel_tol=0, abs_tol=1e-6)
                result["minute_at_last_minute_close"] = paper._portfolio_value(state, item["minute_close"])
        nasdaq_rows.append({"date": day, "l": signal["target_leverage"],
                            "qo": opens["QQQ"], "to": opens["TQQQ"], "qc": closes["QQQ"], "tc": closes["TQQQ"]})
        if item["research_row"]:
            row = item["research_row"]
            assert (row["signal"], row["l"]) == (signal["session_date"], signal["target_leverage"])
            research_rows.append({"date": day, **row})
        results.append(result)
    frozen = _run(nasdaq_rows)
    archive = _run(research_rows)
    for row, nav in zip(results, frozen["navs"]):
        row["signal_change_only_at_nasdaq_close"] = nav
    for row, nav in zip(results, archive["navs"]):
        row["archived_adjusted_open_research"] = nav
    return {"sessions": results, "signal_change_only_trades": frozen["trades"], "fifo": tax.summary()}


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
