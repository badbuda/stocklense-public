"""Replay the public four-session ST ledger against archived public observations."""
import json
from decimal import Decimal
from pathlib import Path

from stocklens.tax_research import TaxBook

SNAPSHOT = Path(__file__).parent / "reports/epoch5_20261130/observations.json"
def D(n):
    return Decimal(str(n))


def match(actual, expected, field):
    if abs(D(actual) - D(expected)) > D("0.000001"):
        raise ValueError(field)


def replay(snapshot):
    book = TaxBook()
    cash = D(snapshot["opening_cash"])
    fees = slippage = D(0)
    output = []
    prior = "2026-11-23"
    for session in snapshot["sessions"]:
        day = session["date"]
        prices = session["prices"]
        row = session["published_paper"]
        if row["execution_signal"]["session_date"] != prior or len(row["trades"]) != row["trade_count"]:
            raise ValueError("signal date or trade count")
        prior = day
        fx = session["boi_ils_per_usd"]
        for trade in row["trades"]:
            symbol, side, qty = trade["symbol"], trade["side"], trade["qty"]
            if (side, trade["time_et"]) not in (("BUY", "09:32"), ("SELL", "09:31")) or type(qty) is not int or qty <= 0:
                raise ValueError("modeled execution contract")
            ref = D(prices[symbol]["execution_minute_opens"][trade["time_et"]])
            price = D(trade["modeled_fill_price"])
            buying = side == "BUY"
            match(price, ref * D("1.001" if buying else "0.999"), "fill")
            gross = price * qty
            fee = gross * D("0.0002")
            cash += (-gross if buying else gross) - fee
            fees += fee
            slippage += abs(price - ref) * qty
            record = book.buy if buying else book.sell
            record(day, symbol, qty, price, fee, fx)
        nav = cash
        official_nav = cash
        for symbol, observations in prices.items():
            shares = book.quantity(symbol)
            match(shares, row[symbol.lower() + "_shares"], "shares")
            nav += shares * D(observations["last_minute_close"])
            official_nav += shares * D(observations["daily_nasdaq"]["close"])
        for key, actual in (("cash", cash), ("cumulative_fees", fees),
                            ("cumulative_slippage_cost", slippage)):
            match(actual, row[key], key)
        output.append({"date": day, "published_paper_nav": row["equity"], "minute_nav": float(nav),
                       "minute_minus_paper_usd": float(nav - D(row["equity"])), "nasdaq_close_nav": float(official_nav),
                       "nasdaq_minus_paper_usd": float(official_nav - D(row["equity"]))})
    return {"sessions": output, "tax_scenario": book.summary(),
            "sales": [r for r in book.events if r["side"] == "SELL"]}


if __name__ == "__main__":
    print(json.dumps(replay(json.loads(SNAPSHOT.read_text())), indent=2))
