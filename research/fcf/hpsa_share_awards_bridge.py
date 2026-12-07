from __future__ import annotations

import argparse
import json
from pathlib import Path


def calculate_award_bridge(snapshot: dict) -> dict:
    dsu = snapshot["dsus"]
    psu = snapshot["psu_rsu"]
    cash = snapshot["cash_flow_context"]

    dsu_unit_settlement = dsu["units_settled"] * dsu["settlement_price_cad"] / 1_000_000
    dsu_liability_settlement = (
        dsu["opening_liability_m"] + dsu["expense_m"] - dsu["closing_liability_m"]
    )
    if abs(dsu_unit_settlement - dsu_liability_settlement) > 0.001:
        raise ValueError("DSU unit-price settlement does not reconcile to liability movement")

    psu_rsu_implied_settlement = (
        psu["opening_liability_m"] + psu["expense_m"] - psu["closing_liability_m"]
    )
    if psu_rsu_implied_settlement < 0:
        raise ValueError("PSU/RSU implied settlement cannot be negative")

    total_expense = dsu["expense_m"] + psu["expense_m"]
    if abs(total_expense - cash["share_based_compensation_addback_m"]) > 0.001:
        raise ValueError("award expenses do not reconcile to cash-flow share-based-compensation addback")

    total_cash_settlement = dsu_unit_settlement + psu_rsu_implied_settlement
    opening_liabilities = dsu["opening_liability_m"] + psu["opening_liability_m"]
    closing_liabilities = dsu["closing_liability_m"] + psu["closing_liability_m"]
    liability_change = closing_liabilities - opening_liabilities
    if abs((total_expense - total_cash_settlement) - liability_change) > 0.001:
        raise ValueError("combined award liability roll-forward does not reconcile")

    pre_wc_fcf = cash["pre_working_capital_fcf_m"]
    return {
        "period": snapshot["period"],
        "availability_date": snapshot["availability_date"],
        "dsu_cash_settlement_m": round(dsu_unit_settlement, 6),
        "dsu_liability_implied_settlement_m": round(dsu_liability_settlement, 6),
        "psu_rsu_cash_settlement_m": round(psu_rsu_implied_settlement, 6),
        "psu_rsu_settlement_is_inferred": True,
        "total_cash_settlement_m": round(total_cash_settlement, 6),
        "share_based_compensation_expense_m": round(total_expense, 6),
        "opening_award_liabilities_m": round(opening_liabilities, 6),
        "closing_award_liabilities_m": round(closing_liabilities, 6),
        "net_award_liability_increase_m": round(liability_change, 6),
        "cash_settlement_adjusted_pre_working_capital_fcf_m": round(
            pre_wc_fcf - total_cash_settlement, 6
        ),
        "expense_adjusted_pre_working_capital_fcf_m": round(
            pre_wc_fcf - total_expense, 6
        ),
        "reported_fcf_unchanged_m": round(cash["reported_fcf_m"], 6),
        "interpretation": (
            "Use the expense-adjusted measure as a conservative owner-cost diagnostic. "
            "The settlement-adjusted measure preserves actual cash payments but retains "
            "the net accrued-liability build. Neither is an issuer-defined FCF measure."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    snapshot = json.loads(args.input.read_text(encoding="utf-8"))
    result = calculate_award_bridge(snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
