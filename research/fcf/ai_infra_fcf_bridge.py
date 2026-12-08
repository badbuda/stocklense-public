from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def capital_expenditures_total(company: dict) -> float:
    ppe = company.get("property_plant_equipment_capex_m")
    intangible = company.get("intangible_asset_capex_m")
    if ppe is None and intangible is None:
        return company["capital_expenditures_m"]
    total = float(ppe or 0.0) + float(intangible or 0.0)
    if abs(total - company["capital_expenditures_m"]) > 1e-6:
        raise ValueError("capital_expenditures_m does not equal PP&E plus intangible capex")
    return total


def bridge(company: dict) -> dict:
    months = company["period_months"]
    if months <= 0 or months > 12:
        raise ValueError("period_months must be between 1 and 12")
    if company["diluted_shares_m"] <= 0 or company["market_cap_m"] <= 0:
        raise ValueError("shares and market cap must be positive")
    capex = capital_expenditures_total(company)
    reported_fcf = (
        company["net_cash_from_operations_m"]
        - capex
        + company.get("proceeds_from_asset_sales_m", 0.0)
    )
    pre_wc_cfo = company["net_cash_from_operations_m"] - company["net_change_in_operating_working_capital_m"]
    pre_wc_fcf = pre_wc_cfo - capex + company.get("proceeds_from_asset_sales_m", 0.0)
    annualization = 12.0 / months
    annualized_reported_fcf = reported_fcf * annualization
    annualized_pre_wc_fcf = pre_wc_fcf * annualization
    return {
        "ticker": company["ticker"], "company": company["company"], "currency": company["currency"],
        "reporting_period_end": company["reporting_period_end"], "period_months": months,
        "net_cash_from_operations_m": company["net_cash_from_operations_m"],
        "net_change_in_operating_working_capital_m": company["net_change_in_operating_working_capital_m"],
        "capital_expenditures_m": capex,
        "property_plant_equipment_capex_m": company.get("property_plant_equipment_capex_m"),
        "intangible_asset_capex_m": company.get("intangible_asset_capex_m"),
        "proceeds_from_asset_sales_m": company.get("proceeds_from_asset_sales_m", 0.0),
        "reported_fcf_m": reported_fcf, "pre_working_capital_cfo_m": pre_wc_cfo,
        "pre_working_capital_fcf_m": pre_wc_fcf,
        "annualized_reported_fcf_m": annualized_reported_fcf,
        "annualized_pre_working_capital_fcf_m": annualized_pre_wc_fcf,
        "market_cap_m": company["market_cap_m"], "diluted_shares_m": company["diluted_shares_m"],
        "annualized_reported_fcf_per_diluted_share": annualized_reported_fcf / company["diluted_shares_m"],
        "annualized_pre_working_capital_fcf_per_diluted_share": annualized_pre_wc_fcf / company["diluted_shares_m"],
        "reported_fcf_yield": annualized_reported_fcf / company["market_cap_m"],
        "pre_working_capital_fcf_yield": annualized_pre_wc_fcf / company["market_cap_m"],
        "share_based_compensation_m": company.get("share_based_compensation_9m_m", company.get("share_based_compensation_12m_m")),
        "share_based_compensation_classification": company.get("share_based_compensation_classification", "not_disclosed"),
        "annualization_is_forecast": False,
    }


def build_bridges(snapshot: dict) -> list[dict]:
    return [bridge(c) for c in snapshot["companies"]]


def write_outputs(snapshot_path: Path, output_dir: Path) -> dict:
    snapshot = json.loads(snapshot_path.read_text())
    rows = build_bridges(snapshot)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "ai_infra_fcf_bridge.csv"
    json_path = output_dir / "ai_infra_fcf_bridge.json"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(json.dumps({"as_of": snapshot["as_of"], "rows": rows}, indent=2))
    return {"row_count": len(rows), "csv": str(csv_path), "json": str(json_path)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write_outputs(args.snapshot, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
