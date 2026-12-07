from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Iterable


def scenario(company: dict, years: int, exit_ps: float, annual_dilution: float) -> dict:
    if years <= 0:
        raise ValueError("years must be positive")
    if exit_ps <= 0 or company["price_to_sales"] <= 0:
        raise ValueError("price-to-sales multiples must be positive")
    if annual_dilution < 0:
        raise ValueError("annual_dilution cannot be negative")
    dilution_factor = (1.0 + annual_dilution) ** years
    required_market_cap = company["market_cap"] * 10.0 * dilution_factor
    revenue_factor = 10.0 * company["price_to_sales"] * dilution_factor / exit_ps
    required_revenue = None
    if company.get("ttm_revenue") is not None:
        required_revenue = company["ttm_revenue"] * revenue_factor
    return {
        "ticker": company["ticker"],
        "company": company["company"],
        "currency": company["currency"],
        "years": years,
        "exit_price_to_sales": exit_ps,
        "annual_share_dilution": annual_dilution,
        "share_count_factor": dilution_factor,
        "target_market_cap_10x_per_share": required_market_cap,
        "required_revenue_multiple_vs_today": revenue_factor,
        "required_revenue_cagr": revenue_factor ** (1.0 / years) - 1.0,
        "required_market_cap_cagr": (10.0 * dilution_factor) ** (1.0 / years) - 1.0,
        "required_revenue_local_billions": required_revenue,
    }


def build_scenarios(
    snapshot: dict,
    horizons: Iterable[int] = (5, 10),
    exit_multiples: Iterable[float] = (2.0, 3.0, 5.0, 8.0),
    dilution_rates: Iterable[float] = (0.0, 0.01, 0.03, 0.05),
) -> list[dict]:
    return [
        scenario(company, years, exit_ps, dilution)
        for company in snapshot["companies"]
        for years in horizons
        for exit_ps in exit_multiples
        for dilution in dilution_rates
    ]


def write_outputs(snapshot_path: Path, output_dir: Path) -> dict:
    snapshot = json.loads(snapshot_path.read_text())
    rows = build_scenarios(snapshot)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "ai_infra_10x_scenarios.csv"
    json_path = output_dir / "ai_infra_10x_scenarios.json"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(json.dumps({"as_of": snapshot["as_of"], "rows": rows}, indent=2))
    return {"scenario_count": len(rows), "csv": str(csv_path), "json": str(json_path)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write_outputs(args.snapshot, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
