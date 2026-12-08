"""Run python -m research.receipt_attribution from repository root."""
import csv
import hashlib
import json
from pathlib import Path

from observed_etf_two_question_audit import _run
from stocklens import paper
from stocklens.core import weights_for_leverage

ROOT = Path(__file__).parent / "reports/epoch5_dec04"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def match(actual, expected, label):
    check(abs(float(actual) - expected) < 1e-7, label)


def load(root=ROOT):
    source = json.loads((root / "input.json").read_text())
    tables = []
    for name in ("sessions.csv", "trades.csv"):
        data = (root / name).read_bytes()
        check(hashlib.sha256(data).hexdigest() == source["manifest"][name], name)
        tables.append(list(csv.DictReader(data.decode().splitlines())))
    return tables[0], tables[1], source["daily"]


def bridge(rows, trades, history, *, through="2026-12-04"):
    daily = history[1:]
    check(len(rows) == len(daily) >= 8 and history[0]["date"] == "2026-11-23"
          and daily[-1]["date"] == through, "window")
    navs = _run(daily)["navs"]
    state = paper.new_state()
    cash, fees, slip, cursor = 100000., 0., 0., 0
    holdings = dict(QQQ=0, TQQQ=0)
    results = []
    for i, (r, d, nav) in enumerate(zip(rows, daily, navs)):
        day, prev = d["date"], history[i]["date"]
        check(r["session_date"] == day > prev == r["signal_date"] == d["signal"], "lag")
        check(float(r["target_leverage"]) == d["l"] == 1.25 and
              r["signal_action"] == "NO_CHANGE", "decision")
        match(r["dividends_credited_session"], 0, "unsupported distribution")
        turnover = 0.
        seen = set()
        for _ in range(int(r["trade_count_session"])):
            check(cursor < len(trades), "missing fill")
            t = trades[cursor]
            cursor += 1
            symbol, side = t["symbol"], t["side"]
            check(t["execution_session"] == day and t["signal_date"] == prev
                  and symbol in holdings and (symbol, side) not in seen, "duplicate or misplaced")
            seen.add((symbol, side))
            check((side, t["time_et"]) in [("SELL", "09:31"), ("BUY", "09:32")], "clock")
            qty, price = int(t["qty"]), float(t["reference_price"])
            check(qty > 0 and price > 0, "invalid fill")
            sign = 1 if side == "BUY" else -1
            fill = price * (1 + sign * .001)
            gross = qty * fill
            fee, impact = gross * .0002, qty * price * .001
            for k, v in zip(("modeled_fill_price", "gross_notional", "fee", "modeled_slippage_cost"),
                            (fill, gross, fee, impact)):
                match(t[k], v, k)
            fees += fee
            slip += impact
            turnover += gross
            cash -= sign * gross + fee
            holdings[symbol] += sign * qty
            check(cash >= 0 and holdings[symbol] >= 0, "unfunded")
        for k, v in zip(("cash", "cumulative_fees", "cumulative_slippage_cost", "turnover_notional"),
                        (cash, fees, slip, turnover)):
            match(r[k], v, k)
        for s, n in holdings.items():
            match(r[s.lower() + "_shares"], n, s)
        marked = cash + sum(n * float(r[s.lower() + "_close"]) for s, n in holdings.items())
        match(r["equity"], marked, "equity")
        opens = dict(QQQ=d["qo"], TQQQ=d["to"])
        closes = dict(QQQ=d["qc"], TQQQ=d["tc"])
        common = cash + sum(n * closes[s] for s, n in holdings.items())
        q, t = weights_for_leverage(d["l"])
        signal = {"latest": {"asof_date": prev, "qqq_weight": q*.985, "tqqq_weight": t*.985},
                  "action": r["signal_action"]}
        market = paper.SessionMarket(day, opens, opens, closes, {}, {})
        paper.rebalance_if_required(state, signal, market, i == 0)
        reb = paper._portfolio_value(state, closes)
        results.append(dict(date=day, research=nav, policy=reb-nav, execution_path=common-reb,
                            marks=marked-common, paper=marked, open_policy_orders=state["trade_count"]))
    check(cursor == len(trades), "unused fills")
    return results


if __name__ == "__main__":
    print(json.dumps(bridge(*load()), indent=2))
