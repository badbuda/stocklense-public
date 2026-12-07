from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def analyze(panel: dict) -> list[dict]:
    rows = panel["series"]
    if len(rows) != 12:
        raise ValueError(f"expected 12 quarters, got {len(rows)}")
    periods = [r["period"] for r in rows]
    if len(periods) != len(set(periods)):
        raise ValueError("duplicate quarter")
    out = []
    for i, row in enumerate(rows):
        if row["sales"] <= 0 or row["adjusted_ebitda"] <= 0:
            raise ValueError(f"invalid operating metric in {row['period']}")
        x = dict(row)
        x["adjusted_ebitda_margin_pct"] = 100.0 * row["adjusted_ebitda"] / row["sales"]
        x["cfo_to_adjusted_ebitda_pct"] = 100.0 * row["operating_cash_flow"] / row["adjusted_ebitda"]
        if i >= 4:
            prior = rows[i - 4]
            x["sales_yoy_pct"] = 100.0 * (row["sales"] / prior["sales"] - 1.0)
            x["adjusted_ebitda_yoy_pct"] = 100.0 * (row["adjusted_ebitda"] / prior["adjusted_ebitda"] - 1.0)
            x["cfo_yoy_pct"] = (
                100.0 * (row["operating_cash_flow"] / prior["operating_cash_flow"] - 1.0)
                if prior["operating_cash_flow"] > 0 and row["operating_cash_flow"] > 0
                else None
            )
        else:
            x["sales_yoy_pct"] = None
            x["adjusted_ebitda_yoy_pct"] = None
            x["cfo_yoy_pct"] = None
        if i >= 3:
            window = rows[i - 3:i + 1]
            ttm_sales = sum(r["sales"] for r in window)
            ttm_adj_ebitda = sum(r["adjusted_ebitda"] for r in window)
            ttm_cfo = sum(r["operating_cash_flow"] for r in window)
            x["ttm_sales"] = ttm_sales
            x["ttm_adjusted_ebitda"] = ttm_adj_ebitda
            x["ttm_operating_cash_flow"] = ttm_cfo
            x["ttm_adjusted_ebitda_margin_pct"] = 100.0 * ttm_adj_ebitda / ttm_sales
            x["ttm_cfo_to_adjusted_ebitda_pct"] = 100.0 * ttm_cfo / ttm_adj_ebitda
        else:
            for k in ("ttm_sales", "ttm_adjusted_ebitda", "ttm_operating_cash_flow",
                      "ttm_adjusted_ebitda_margin_pct", "ttm_cfo_to_adjusted_ebitda_pct"):
                x[k] = None
        out.append(x)
    return out


def write_outputs(input_path: Path, output_dir: Path) -> dict:
    panel = json.loads(input_path.read_text(encoding="utf-8"))
    rows = analyze(panel)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "hpsa_12q_operating_cash_conversion.json"
    csv_path = output_dir / "hpsa_12q_operating_cash_conversion.csv"
    json_path.write_text(json.dumps({"as_of": panel["as_of"], "rows": rows}, indent=2))
    fieldnames = list(dict.fromkeys(key for row in rows for key in row))
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    latest = rows[-1]
    return {
        "quarter_count": len(rows),
        "latest_period": latest["period"],
        "ttm_sales": latest["ttm_sales"],
        "ttm_adjusted_ebitda": latest["ttm_adjusted_ebitda"],
        "ttm_operating_cash_flow": latest["ttm_operating_cash_flow"],
        "ttm_cfo_to_adjusted_ebitda_pct": latest["ttm_cfo_to_adjusted_ebitda_pct"],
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
