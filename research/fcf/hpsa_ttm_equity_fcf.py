from __future__ import annotations

import argparse
import json
from pathlib import Path


def compute(snapshot: dict) -> dict:
    fy = snapshot["periods"]["fy2025"]
    prior = snapshot["periods"]["nine_months_2025"]
    current = snapshot["periods"]["nine_months_2026"]
    market = snapshot["market"]
    debt = snapshot["balance_sheet"]

    def ttm(field: str) -> float:
        return round(fy[field] + current[field] - prior[field], 6)

    ttm_cfo = ttm("cfo_m")
    ttm_capex = ttm("capex_m")
    ttm_working_capital = ttm("working_capital_change_m")
    ttm_interest_paid = ttm("interest_paid_m")
    ttm_lease_payments = ttm("lease_payments_m")
    ttm_sbc = ttm("sbc_expense_m")
    ttm_sales = ttm("sales_m")
    ttm_net_income = ttm("net_income_m")
    ttm_ebitda = ttm("ebitda_m")
    ttm_adjusted_ebitda = ttm("adjusted_ebitda_m")

    reported_fcf = round(ttm_cfo - ttm_capex, 6)
    cash_to_equity_fcf = round(reported_fcf - ttm_interest_paid - ttm_lease_payments, 6)
    pre_wc_fcf = round(reported_fcf - ttm_working_capital, 6)
    sbc_adjusted_pre_wc_fcf = round(pre_wc_fcf - ttm_sbc, 6)
    normalized_cash_to_equity_fcf = round(
        sbc_adjusted_pre_wc_fcf - ttm_interest_paid - ttm_lease_payments, 6
    )

    shares = market["total_shares_m"]
    price = market["price_cad"]
    market_cap = round(price * shares, 6)
    net_debt = debt["net_debt_including_leases_m"]
    enterprise_value = round(market_cap + net_debt, 6)
    reported_fcf_per_share = round(cash_to_equity_fcf / shares, 6)
    normalized_fcf_per_share = round(normalized_cash_to_equity_fcf / shares, 6)

    scenarios = {}
    for years in snapshot["scenario_assumptions"]["horizons_years"]:
        rows = []
        for growth in snapshot["scenario_assumptions"]["fcf_per_share_growth_rates"]:
            future_fcf_per_share = normalized_fcf_per_share * ((1 + growth) ** years)
            for multiple in snapshot["scenario_assumptions"]["terminal_price_to_fcf_multiples"]:
                terminal_price = future_fcf_per_share * multiple
                rows.append({
                    "years": years,
                    "fcf_per_share_growth": growth,
                    "terminal_price_to_fcf": multiple,
                    "terminal_fcf_per_share_cad": round(future_fcf_per_share, 6),
                    "terminal_price_cad": round(terminal_price, 6),
                    "price_return_pct": round((terminal_price / price - 1) * 100, 4),
                    "price_cagr_pct": round(((terminal_price / price) ** (1 / years) - 1) * 100, 4),
                })
        scenarios[str(years)] = rows

    ten_x_price = price * 10
    ten_x_hurdles = []
    for multiple in snapshot["scenario_assumptions"]["terminal_price_to_fcf_multiples"]:
        required_fcf_per_share = ten_x_price / multiple
        required_cagr = (required_fcf_per_share / normalized_fcf_per_share) ** 0.1 - 1
        ten_x_hurdles.append({
            "terminal_price_to_fcf": multiple,
            "required_fcf_per_share_cad": round(required_fcf_per_share, 6),
            "required_10y_fcf_per_share_cagr_pct": round(required_cagr * 100, 4),
        })

    return {
        "as_of": snapshot["as_of"],
        "ticker": snapshot["ticker"],
        "currency": snapshot["currency"],
        "market": {
            "price_cad": price,
            "price_timestamp": market["price_timestamp"],
            "total_shares_m": shares,
            "market_cap_m": market_cap,
            "enterprise_value_including_leases_m": enterprise_value,
            "net_debt_including_leases_m": net_debt,
        },
        "ttm": {
            "net_cash_from_operations_m": ttm_cfo,
            "capex_m": ttm_capex,
            "working_capital_change_m": ttm_working_capital,
            "reported_fcf_pre_interest_m": reported_fcf,
            "cash_interest_paid_m": ttm_interest_paid,
            "lease_payments_m": ttm_lease_payments,
            "cash_to_equity_fcf_after_interest_and_leases_m": cash_to_equity_fcf,
            "share_based_compensation_expense_m": ttm_sbc,
            "pre_working_capital_fcf_m": pre_wc_fcf,
            "sbc_adjusted_pre_working_capital_fcf_m": sbc_adjusted_pre_wc_fcf,
            "normalized_cash_to_equity_fcf_m": normalized_cash_to_equity_fcf,
            "sales_m": ttm_sales,
            "net_income_m": ttm_net_income,
            "ebitda_m": ttm_ebitda,
            "adjusted_ebitda_m": ttm_adjusted_ebitda,
        },
        "per_share_and_multiples": {
            "reported_cash_to_equity_fcf_per_share_cad": reported_fcf_per_share,
            "normalized_cash_to_equity_fcf_per_share_cad": normalized_fcf_per_share,
            "reported_cash_to_equity_fcf_yield_pct": round(cash_to_equity_fcf / market_cap * 100, 4),
            "normalized_cash_to_equity_fcf_yield_pct": round(normalized_cash_to_equity_fcf / market_cap * 100, 4),
            "price_to_normalized_cash_to_equity_fcf": round(price / normalized_fcf_per_share, 4),
            "pe_ttm": round(price / (ttm_net_income / shares), 4),
            "ev_to_ebitda": round(enterprise_value / ttm_ebitda, 4),
            "ev_to_adjusted_ebitda": round(enterprise_value / ttm_adjusted_ebitda, 4),
            "net_debt_to_adjusted_ebitda": round(net_debt / ttm_adjusted_ebitda, 4),
            "dividend_yield_pct": round(market["annual_dividend_per_share_cad"] / price * 100, 4),
            "drawdown_from_q3_2026_reference_pct": round((price / market["q3_2026_reference_price_cad"] - 1) * 100, 4),
            "drawdown_from_52w_high_pct": round((price / market["high_52w_cad"] - 1) * 100, 4),
        },
        "scenarios": scenarios,
        "ten_x_hurdle": ten_x_hurdles,
        "methodology": {
            "ttm": "FY2025 + 9M2026 - 9M2025",
            "normalized_cash_to_equity_fcf": "TTM CFO - capex - working-capital cash use - share-based compensation expense - cash interest paid - lease payments",
            "scenario_note": "Terminal multiple sensitivity only; no discounting, dividend reinvestment, future net-debt change, share dilution, acquisitions or buybacks.",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    snapshot = json.loads(args.input.read_text(encoding="utf-8"))
    result = compute(snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
