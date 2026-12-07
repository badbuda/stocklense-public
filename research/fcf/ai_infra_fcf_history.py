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


def calculate_period(period: dict) -> dict:
    capex = capital_expenditures_total(period)
    reported = period["net_cash_from_operations_m"] - capex + period.get("proceeds_from_asset_sales_m", 0.0)
    pre_wc_cfo = period["net_cash_from_operations_m"] - period["net_change_in_operating_working_capital_m"]
    pre_wc = pre_wc_cfo - capex + period.get("proceeds_from_asset_sales_m", 0.0)
    return {**period, "reported_fcf_m": reported, "pre_working_capital_cfo_m": pre_wc_cfo, "pre_working_capital_fcf_m": pre_wc}


def build_history(snapshot: dict) -> list[dict]:
    rows = [calculate_period(p) for p in snapshot["periods"]]
    rows.sort(key=lambda x: (x["ticker"], x["period_order"]))
    previous = {}
    for row in rows:
        key = (row["ticker"], row["series_basis"])
        prior = previous.get(key)
        if prior and prior["pre_working_capital_fcf_m"] != 0:
            row["pre_wc_fcf_growth_vs_prior_same_basis"] = row["pre_working_capital_fcf_m"] / prior["pre_working_capital_fcf_m"] - 1.0
            row["reported_fcf_growth_vs_prior_same_basis"] = (
                row["reported_fcf_m"] / prior["reported_fcf_m"] - 1.0
                if prior["reported_fcf_m"] > 0 and row["reported_fcf_m"] > 0 else None
            )
        else:
            row["pre_wc_fcf_growth_vs_prior_same_basis"] = None
            row["reported_fcf_growth_vs_prior_same_basis"] = None
        previous[key] = row
    return rows


def write_outputs(snapshot_path: Path, output_dir: Path) -> dict:
    snapshot = json.loads(snapshot_path.read_text())
    rows = build_history(snapshot)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "ai_infra_fcf_history.csv"
    json_path = output_dir / "ai_infra_fcf_history.json"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(json.dumps({"as_of": snapshot["as_of"], "rows": rows}, indent=2))
    return {"period_count": len(rows), "csv": str(csv_path), "json": str(json_path)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write_outputs(args.snapshot, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
