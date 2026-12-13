"""Paired daily-open approximation with prior-session signals and prior-date FX."""
import argparse
import csv
import json
from bisect import bisect_left
from datetime import date
from pathlib import Path

from research.rebalance_tax_study import replay

REPORT = Path(__file__).parent / "reports/sl51_bands_dec13"


def build(history, rates):
    days = sorted(rates)
    events = []
    previous = None
    for row in history:
        day = row["date"]
        if row["signal"] >= day or (previous and row["signal"] != previous["date"]):
            raise ValueError("Nonconsecutive execution signal")
        index = bisect_left(days, day) - 1
        if index < 0:
            raise ValueError("Prior FX missing")
        fx_date = days[index]
        age = (date.fromisoformat(day) - date.fromisoformat(fx_date)).days
        if age > 10:
            raise ValueError("Prior FX too old")
        event = dict(date=day, leverage=row["l"], fx_age=age, fx_ils_per_usd=rates[fx_date],
                     action="NO_CHANGE" if previous and previous["l"] == row["l"] else "REBALANCE_NEXT_SESSION")
        for ticker in ("qqq", "tqqq"):
            event[ticker+"_0931"] = event[ticker+"_0932"] = row[ticker[0]+"o"]
            event[ticker+"_close"] = row[ticker[0]+"c"]
        events.append(event)
        previous = row
    return events


def study(history):
    with (REPORT / "fx.csv").open() as stream:
        rates = {r["date"]:float(r["ils_per_usd"]) for r in csv.DictReader(stream)}
    events = build(history, rates)
    records = []
    for period in ("full","2018","2020","2022","2025","2026"):
        sample = [e for e in events if period == "full" or e["date"].startswith(period)]
        for band in (0, 25, 50, 100):
            for immediate in (False, True):
                r = replay(sample, band/10000, immediate)
                terminal = r["terminal_liquidation_research"]["estimated_after_tax_value_if_liquidated_usd"]
                records.append(dict(period=period, sessions=len(sample), start=sample[0]["date"],
                                    end=sample[-1]["date"], band_bps=band, immediate=immediate,
                                    terminal_model_usd=terminal, nav_usd=r["nav_usd"],
                                    orders=sum(r["counts"].values()),
                                    terminal_cagr=(terminal/100000)**(365.25/(
                                        date.fromisoformat(sample[-1]["date"])-date.fromisoformat(sample[0]["date"])).days)-1,
                                    turnover_usd=r["total_turnover_usd"], maxdd=r["max_drawdown"],
                                    fee_usd=r["fee_usd"], slippage_usd=r["slippage_usd"]))
    return dict(max_fx_age_days=max(e["fx_age"] for e in events), records=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("history", type=Path)
    rows = json.loads(parser.parse_args().history.read_text())["daily"]
    print(json.dumps(study(rows), indent=2))
