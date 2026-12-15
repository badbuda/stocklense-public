"""Reconcile Monday's ST ledger to Friday's history and same-vendor refetched bars."""
import csv
import hashlib
import json
from pathlib import Path

from paper_rebalance_math import weight_gap
from research.dec10_continuity import ROOT as DEC10
from research.receipt_attribution import bridge, check, load, match

ROOT = Path(__file__).parent / "reports/epoch5_dec14"
DAY = "2026-12-14"


def run():
    sources = json.loads((ROOT / "sources.json").read_text())
    tables = []
    for name in ("sessions.csv", "trades.csv"):
        data = (ROOT / name).read_bytes()
        check(hashlib.sha256(data).hexdigest() == sources["manifest"][name], name)
        tables.append(list(csv.DictReader(data.decode().splitlines())))
    rows, fills = tables
    old_rows, old_fills, _ = load(DEC10)
    check(rows[:-2] == old_rows and fills == old_fills, "December 10 prefix changed")
    friday, monday = rows[-2:]
    check(friday["session_date"] == monday["signal_date"] == "2026-12-11", "prior session")
    check(monday["session_date"] == DAY and int(monday["trade_count_session"]) == 0, "Monday receipt")
    daily = dict(date=DAY, signal=monday["signal_date"], l=float(monday["target_leverage"]))
    holdings = {}
    open_prices = {}
    for symbol in ("QQQ", "TQQQ"):
        quotes = sources["quotes"]
        minute = quotes[symbol + "_1m"]["bars"]
        market_day = quotes[symbol + "_1d"]["bars"][DAY + "T14:30:00+00:00"]
        prefix = symbol[0].lower()
        daily[prefix + "o"] = market_day["open"]
        daily[prefix + "c"] = market_day["close"]
        open_prices[symbol] = minute[DAY + "T14:31:00+00:00"]["open"]
        mark = minute[DAY + "T20:59:00+00:00"]["close"]
        match(monday[symbol.lower() + "_close"], mark, "refetched minute close")
        holdings[symbol] = int(friday[symbol.lower() + "_shares"])
    result = bridge(rows, fills, sources["daily_history"] + [daily], through=DAY)[-1]
    equity = float(friday["cash"]) + sum(holdings[s] * open_prices[s] for s in holdings)
    result["weight_gap_bps"] = 10000 * weight_gap(holdings, {"QQQ": .861875, "TQQQ": .123125},
                                                 open_prices, equity)
    result["paper_minus_research_usd"] = result["paper"] - result["research"]
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
