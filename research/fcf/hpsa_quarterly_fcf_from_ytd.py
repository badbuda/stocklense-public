from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


FLOW_FIELDS = (
    "net_cash_from_operations_m",
    "net_change_in_non_cash_working_capital_m",
    "ppe_capex_m",
    "intangible_capex_m",
    "asset_sale_proceeds_m",
)


def derive_quarters(snapshot: dict) -> list[dict]:
    periods = sorted(snapshot["ytd_periods"], key=lambda x: (x["fiscal_year"], x["ytd_months"]))
    grouped: dict[int, list[dict]] = {}
    for period in periods:
        if period["ytd_months"] not in (3, 6, 9):
            raise ValueError("YTD period must be 3, 6 or 9 months")
        grouped.setdefault(period["fiscal_year"], []).append(period)

    rows = []
    for year, ytd_rows in sorted(grouped.items()):
        months = [x["ytd_months"] for x in ytd_rows]
        if months != [3, 6, 9]:
            raise ValueError(f"{year} must contain 3M, 6M and 9M YTD filings")
        previous = {field: 0.0 for field in FLOW_FIELDS}
        previous_months = 0
        for item in ytd_rows:
            quarter_number = item["ytd_months"] // 3
            row = {
                "period": f"{year}-Q{quarter_number}",
                "fiscal_year": year,
                "quarter": quarter_number,
                "period_end": item["period_end"],
                "source_id": item["source_id"],
                "ytd_months": item["ytd_months"],
            }
            for field in FLOW_FIELDS:
                row[field] = item.get(field, 0.0) - previous[field]
            row["total_capex_m"] = row["ppe_capex_m"] + row["intangible_capex_m"]
            row["reported_fcf_m"] = (
                row["net_cash_from_operations_m"]
                - row["total_capex_m"]
                + row["asset_sale_proceeds_m"]
            )
            row["pre_working_capital_fcf_m"] = (
                row["reported_fcf_m"] - row["net_change_in_non_cash_working_capital_m"]
            )
            row["ytd_difference_months"] = item["ytd_months"] - previous_months
            rows.append(row)
            previous = {field: item.get(field, 0.0) for field in FLOW_FIELDS}
            previous_months = item["ytd_months"]

    expected = [
        "2025-Q1", "2025-Q2", "2025-Q3",
        "2026-Q1", "2026-Q2", "2026-Q3",
    ]
    if [x["period"] for x in rows] != expected:
        raise ValueError("quarter sequence mismatch")
    return rows


def write_outputs(input_path: Path, output_dir: Path) -> dict:
    snapshot = json.loads(input_path.read_text(encoding="utf-8"))
    rows = derive_quarters(snapshot)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "hpsa_quarterly_fcf_2025q1_2026q3.json"
    csv_path = output_dir / "hpsa_quarterly_fcf_2025q1_2026q3.csv"
    json_path.write_text(json.dumps({"as_of": snapshot["as_of"], "rows": rows}, indent=2))
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    by_year = {}
    for row in rows:
        totals = by_year.setdefault(row["fiscal_year"], {field: 0.0 for field in FLOW_FIELDS})
        for field in FLOW_FIELDS:
            totals[field] += row[field]
    return {"quarter_count": len(rows), "by_year": by_year, "json": str(json_path), "csv": str(csv_path)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write_outputs(args.input, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
