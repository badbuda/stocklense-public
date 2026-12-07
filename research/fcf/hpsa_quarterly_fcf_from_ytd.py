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
DERIVED_FIELDS = (
    "total_capex_m",
    "reported_fcf_m",
    "pre_working_capital_fcf_m",
)
VALID_YTD_MONTHS = (3, 6, 9, 12)


def derive_quarters(snapshot: dict) -> list[dict]:
    periods = sorted(snapshot["ytd_periods"], key=lambda x: (x["fiscal_year"], x["ytd_months"]))
    grouped: dict[int, list[dict]] = {}
    for period in periods:
        if period["ytd_months"] not in VALID_YTD_MONTHS:
            raise ValueError("YTD period must be 3, 6, 9 or 12 months")
        grouped.setdefault(period["fiscal_year"], []).append(period)

    rows = []
    for year, ytd_rows in sorted(grouped.items()):
        months = [x["ytd_months"] for x in ytd_rows]
        if months[0] == 9:
            # A 9M opening row is an explicit baseline used only to derive Q4.
            if months != [9, 12]:
                raise ValueError(f"{year} partial-year history must contain 9M and FY")
            previous_item = ytd_rows[0]
            previous = {field: previous_item.get(field, 0.0) for field in FLOW_FIELDS}
            previous_months = 9
            output_rows = ytd_rows[1:]
        else:
            if months[0] != 3 or any(b - a != 3 for a, b in zip(months, months[1:])):
                raise ValueError(f"{year} must contain a contiguous sequence beginning at 3M")
            previous_item = None
            previous = {field: 0.0 for field in FLOW_FIELDS}
            previous_months = 0
            output_rows = ytd_rows

        for item in output_rows:
            if item["ytd_months"] - previous_months != 3:
                raise ValueError(f"{year} contains a missing or non-quarterly YTD interval")
            quarter_number = item["ytd_months"] // 3
            row = {
                "period": f"{year}-Q{quarter_number}",
                "fiscal_year": year,
                "quarter": quarter_number,
                "period_end": item["period_end"],
                "source_id": item["source_id"],
                "source_ids": (
                    ([previous_item["source_id"]] if previous_item else [])
                    + [item["source_id"]]
                ),
                "ytd_months": item["ytd_months"],
                "ytd_difference_months": item["ytd_months"] - previous_months,
            }
            published_dates = [
                value for value in (
                    previous_item.get("source_published") if previous_item else None,
                    item.get("source_published"),
                ) if value
            ]
            if published_dates:
                row["source_published_dates"] = published_dates
                row["availability_date"] = max(published_dates)

            for field in FLOW_FIELDS:
                row[field] = round(item.get(field, 0.0) - previous[field], 6)
            row["total_capex_m"] = round(row["ppe_capex_m"] + row["intangible_capex_m"], 6)
            row["reported_fcf_m"] = round(
                row["net_cash_from_operations_m"]
                - row["total_capex_m"]
                + row["asset_sale_proceeds_m"],
                6,
            )
            row["pre_working_capital_fcf_m"] = round(
                row["reported_fcf_m"] - row["net_change_in_non_cash_working_capital_m"],
                6,
            )
            rows.append(row)
            previous = {field: item.get(field, 0.0) for field in FLOW_FIELDS}
            previous_months = item["ytd_months"]
            previous_item = item

    actual_periods = [x["period"] for x in rows]
    expected_periods = snapshot.get("expected_periods")
    if expected_periods is not None and actual_periods != expected_periods:
        raise ValueError("quarter sequence mismatch")
    if not rows:
        raise ValueError("no discrete quarters derived")
    return rows


def write_outputs(input_path: Path, output_dir: Path) -> dict:
    snapshot = json.loads(input_path.read_text(encoding="utf-8"))
    rows = derive_quarters(snapshot)
    output_dir.mkdir(parents=True, exist_ok=True)
    first_year, first_quarter = rows[0]["period"].split("-Q")
    last_year, last_quarter = rows[-1]["period"].split("-Q")
    coverage = f"{first_year}q{first_quarter}_{last_year}q{last_quarter}"
    json_path = output_dir / f"hpsa_quarterly_fcf_{coverage}.json"
    csv_path = output_dir / f"hpsa_quarterly_fcf_{coverage}.csv"
    payload = {
        "as_of": snapshot["as_of"],
        "ticker": snapshot.get("ticker", "HPS.A"),
        "company": snapshot.get("company", "Hammond Power Solutions"),
        "currency": snapshot.get("currency", "CAD"),
        "coverage": {"start": rows[0]["period"], "end": rows[-1]["period"]},
        "rows": rows,
    }
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    by_year = {}
    for row in rows:
        totals = by_year.setdefault(
            row["fiscal_year"],
            {field: 0.0 for field in (*FLOW_FIELDS, *DERIVED_FIELDS)},
        )
        for field in (*FLOW_FIELDS, *DERIVED_FIELDS):
            totals[field] += row[field]
    return {
        "quarter_count": len(rows),
        "by_year": by_year,
        "json": str(json_path),
        "csv": str(csv_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write_outputs(args.input, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
