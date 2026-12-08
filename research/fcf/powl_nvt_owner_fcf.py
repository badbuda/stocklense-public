from __future__ import annotations
import argparse
import json
import math
from pathlib import Path

FIELDS = ("cfo", "capex", "asset_sales", "wc_cash", "sbc")

def finite(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise ValueError("non-finite or missing numeric input")
    return x

def ttm(fy, prior, current):
    return {k: round(finite(fy[k]) + finite(current[k]) - finite(prior[k]), 9) for k in FIELDS}

def bridge(row, company, settings):
    values = {k: finite(row[k]) for k in FIELDS}
    market = finite(company["market_cap_m"])
    shares = finite(company["shares_diluted_m"])
    basic = finite(company["basic_shares_m"])
    if min(market, shares, basic) <= 0 or shares < basic or min(values["capex"], values["sbc"]) < 0:
        raise ValueError("invalid shares, valuation, capex or SBC")
    fcf = values["cfo"] - values["capex"] + values["asset_sales"]
    normalized = fcf - values["wc_cash"]
    if normalized <= 0:
        raise ValueError("positive normalized FCF required for multiple sensitivities")
    scenarios = []
    for n in settings["horizons"]:
        for g in settings["future_total_fcf_growth_rates"]:
            for d in settings["future_net_share_growth_rates"]:
                for m in settings["exit_multiples"]:
                    if n <= 0 or m <= 0 or min(g,d) <= -1:
                        raise ValueError("invalid scenario")
                    ratio = normalized / market * ((1+g)/(1+d))**n * m
                    scenarios.append({"years":n,"total_fcf_growth":g,"net_share_growth":d,
                        "exit_multiple":m,"terminal_price_ratio":ratio,"price_cagr":ratio**(1/n)-1})
    hurdles = [{"exit_multiple":m,"net_share_growth":d,
                "required_total_fcf_cagr_10y":(10*market/(m*normalized))**0.1*(1+d)-1}
               for m in settings["exit_multiples"] for d in settings["future_net_share_growth_rates"]]
    return {"period":values,"reported_fcf_m":fcf,"pre_wc_fcf_m":normalized,
        "reported_fcf_yield":fcf/market,"pre_wc_yield":normalized/market,
        "pre_wc_fcf_per_diluted_share":normalized/shares,"pre_wc_multiple":market/normalized,
        "expense_adjusted_pre_wc_fcf_m":normalized-values["sbc"],
        "expense_adjusted_yield":(normalized-values["sbc"])/market,
        "weighted_average_dilution_pct":100*(shares/basic-1),
        "wc_sensitivities":[{"fraction_removed":f,"fcf_m":fcf-f*values["wc_cash"],
            "yield":(fcf-f*values["wc_cash"])/market} for f in settings["wc_normalization_fractions"]],
        "scenario_policy":"Pre-WC FCF with explicit future share dilution; SBC not also deducted.",
        "scenarios":scenarios,"ten_x_hurdles":hurdles}

def acquisition_bridge(a):
    closing_draw = finite(a["term_loan_draw_at_close_m"])+finite(a["revolver_draw_at_close_m"])
    notes = finite(a["notes_already_in_pre_close_debt_m"])
    debt = finite(a["pre_close_gross_debt_m"])+closing_draw
    cash = finite(a["pre_close_cash_m"])+closing_draw-finite(a["cash_purchase_price_m"])
    if cash < 0 or min(closing_draw,notes) < 0 or notes > a["pre_close_gross_debt_m"]:
        raise ValueError("invalid acquisition funding")
    net = debt-cash
    return {"debt_at_close_mechanical_m":debt,"cash_at_close_mechanical_m":cash,
        "net_debt_at_close_mechanical_m":net,
        "net_debt_if_max_earnout_paid_without_offset_m":net+a["max_earnout_m"],
        "new_debt_at_close_m":closing_draw,"total_deal_financing_m":notes+closing_draw,
        "gross_annual_interest_stress_m":[{"variable_rate":r,"annual_interest_m":notes*a["notes_coupon"]+closing_draw*r} for r in a["variable_rate_stresses"]],
        "status":"MECHANICAL_NOT_REPORTED_POST_CLOSE"}

def compute(s):
    if s.get("research_only") is not True:
        raise ValueError("research only")
    p,n,settings=s["powl"],s["nvt"],s["assumptions"]
    powl=bridge(p["fy2026"],p,settings)
    powl["period_end_share_growth_pct"]=100*(p["period_end_shares_m"]/p["prior_period_end_shares_m"]-1)
    powl["pre_wc_less_net_interest_received_before_tax_adjustment_m"]=powl["pre_wc_fcf_m"]-p["net_interest_received_m"]
    nvt=bridge(ttm(n["fy2025"],n["nine_months_2025"],n["nine_months_2026"]),n,settings)
    nvt["acquisition"]=acquisition_bridge(n["acquisition"])
    nvt["gross_financing_stress_no_acquired_fcf"]=[{"variable_rate":x["variable_rate"],
        "stressed_pre_wc_fcf_m":nvt["pre_wc_fcf_m"]-x["annual_interest_m"],
        "stressed_yield":(nvt["pre_wc_fcf_m"]-x["annual_interest_m"])/n["market_cap_m"]}
        for x in nvt["acquisition"]["gross_annual_interest_stress_m"]]
    return {"research_only":True,"as_of":s["as_of"],"POWL":powl,"NVT":nvt,"limitations":s["limitations"]}

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    result=compute(json.loads(args.input.read_text()))
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
