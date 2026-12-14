"""Compare per-order USD drift thresholds on the pinned SL-51 adjusted-open series."""
import argparse
import csv
import json
import sys
from pathlib import Path

from research.historical_band_tax import REPORT, build
from research.rebalance_tax_study import replay


def study(history):
    with (REPORT / "fx.csv").open() as stream:
        rates = {row["date"]: float(row["ils_per_usd"]) for row in csv.DictReader(stream)}
    periods = ("full", "2018", "2020", "2022", "2025", "2026")
    for period in periods:
        sample = [row for row in history if period == "full" or row["date"].startswith(period)]
        events = build(sample, rates)
        for withheld in (False, True):
            for floor in (0, 100, 500, 1000):
                result = replay(events, immediate_tax_withholding=withheld, min_drift_notional_usd=floor)
                net = result["terminal_liquidation_research"]["estimated_after_tax_value_if_liquidated_usd"]
                yield dict(period=period, sessions=len(events), immediate=withheld, floor_usd=floor,
                           terminal_after_tax_usd=net, orders=sum(result["counts"].values()),
                           turnover_usd=result["total_turnover_usd"], maxdd=result["max_drawdown"],
                           accrued_tax_ils=result["estimated_tax_assessed_ils"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("history", type=Path)
    history = json.loads(parser.parse_args().history.read_text())["daily"]
    rows = list(study(history))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
