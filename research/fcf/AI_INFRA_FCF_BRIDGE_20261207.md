# StockLens — AI infrastructure FCF bridge (HPS.A, POWL, NVT)
**As of:** 7 December 2026  
**Status:** point-in-time accounting bridge; research-only, not a forecast or investment recommendation.

## Why this matters

The reverse 10x hurdle model showed the revenue CAGR required under different exit sales multiples. Before building long-range per-share FCF scenarios, we need to establish what current free cash flow actually represents. A single FCF yield can be distorted by customer advances, contract liabilities, working-capital investment, acquisition timing, and share-based compensation.

This batch reconciles three AI power / distribution suppliers using their latest reported statements. HPS.A and NVT are nine-month 2026 periods, annualized by 12/9 only for rough yield comparison. POWL is a full audited fiscal year. The periods are not perfectly comparable.

## Formula and sign convention

- Reported FCF = net cash from operations − capital expenditures + proceeds from asset sales.
- Pre-working-capital FCF = reported FCF − net change in operating working capital.
- Positive working-capital change is a source of cash; negative is a use of cash.
- Nine-month FCF is multiplied by 4/3 for the annualized comparison. This is a run-rate arithmetic step, not a forecast and not seasonally adjusted.
- FCF/share uses diluted weighted-average shares.

Share-based compensation is disclosed separately, not subtracted again from FCF. Equity-settled awards are reflected in diluted shares. Liability-classified awards are tracked as cash obligations. Deducting the full expense from CFO again without reconciling settlements and working-capital liabilities would risk double counting.

## Current results

| Metric | HPS.A | POWL | NVT |
|---|---:|---:|---:|
| Reporting period | 9M to 26 Sep | FY to 30 Sep | 9M to 30 Sep |
| Reported FCF | CAD 57.6M | USD 415.2M | USD 489.0M |
| FCF before working-capital changes | CAD 103.1M | USD 230.3M | USD 674.5M |
| Annualized reported FCF | CAD 76.8M | USD 415.2M | USD 652.0M |
| Annualized pre-WC FCF | CAD 137.5M | USD 230.3M | USD 899.3M |
| Reported FCF yield | 3.52% | 7.15% | 3.68% |
| Pre-WC FCF yield | 6.31% | 3.96% | 5.07% |
| Annualized reported FCF / diluted share | CAD 6.45 | USD 11.35 | USD 3.98 |
| Annualized pre-WC FCF / diluted share | CAD 11.56 | USD 6.30 | USD 5.48 |

FCF yields use approximate market-cap snapshots: HPS.A CAD 2.18B, POWL USD 5.81B, NVT USD 17.73B. Each yield is calculated in the issuer's local currency; the ratios are comparable in principle, but the underlying reporting periods differ.

## Company-level findings

### HPS.A — higher pre-WC FCF, but award liabilities are material

- Nine-month CFO was CAD 81.040M. Working capital used CAD 45.547M, PP&E capex was CAD 21.533M and intangible-asset capex was CAD 1.921M (total CAD 23.454M), leaving reported FCF of CAD 57.586M.
- Removing the working-capital use gives pre-WC CFO of CAD 126.587M and pre-WC FCF of CAD 103.133M.
- Reported net debt excluding capital leases was CAD 352.917M. Gross borrowings were CAD 496.859M and cash CAD 133.963M. Nine-month interest expense was CAD 11.557M; cash interest paid was CAD 9.759M.
- CAD 26.550M of nine-month share-based compensation was liability-classified, not ordinary equity dilution. This comprised CAD 18.662M DSU expense and CAD 7.888M PSU/RSU expense. Related liabilities in payables/accruals were CAD 27.707M and CAD 8.085M respectively, a combined CAD 35.792M. Model these as cash-settled obligations, with settlement timing reconciled against working capital. Do not subtract the full expense again from reported FCF.
- AEG closed on 29 June 2026, so 9M results include the first full quarter of AEG but not a full year of the acquired business. Reported growth is not fully organic.

### POWL — reported FCF is flattered by contract working-capital timing

- FY2026 CFO was USD 433.690M. Capex was USD 18.461M and proceeds from PPE were USD 0.017M, producing reported FCF of USD 415.246M.
- Working-capital movements contributed USD 184.898M to CFO. The largest item was a USD 284.199M cash source from contract assets/liabilities, partly offset by receivables (USD 135.387M use), inventory (USD 32.358M use), and other items.
- Removing the working-capital source gives pre-WC CFO of USD 248.792M and pre-WC FCF of USD 230.348M. This is why the reported FCF yield of 7.15% falls to 3.96% on the pre-WC bridge.
- Cash and short-term investments were USD 860.825M; no amounts were borrowed under the US revolver at 30 September 2026. FY2026 diluted weighted-average shares were 36.581M versus basic shares of 36.405M. Equity-settled SBC was USD 6.790M; use diluted shares and do not deduct SBC again from FCF.
- Contract advances are part of project economics. The research question is whether the cash source is repeatable and whether it converts into recognized revenue and gross profit without later reversal.

### NVT — strong cash generation, but the post-acquisition balance sheet is materially different

- Nine-month continuing-operations CFO was USD 581.9M. Capex was USD 94.6M and asset-sale proceeds USD 1.7M, giving reported FCF of USD 489.0M.
- Working capital used USD 185.5M, so pre-WC FCF was USD 674.5M. Annualized reported and pre-WC FCF yields are approximately 3.68% and 5.07% respectively.
- Nine-month diluted weighted-average shares were 164.0M versus basic shares of 161.7M. Equity-settled SBC was USD 30.9M; use diluted shares and track future dilution separately rather than deducting SBC twice.
- At 30 September, gross debt was USD 2.1966B and cash USD 1.1218B (pre-acquisition net debt about USD 1.075B).
- Maverick Power closed on 1 October for approximately USD 1.75B cash. The filing disclosed approximately USD 1.65B of new indebtedness incurred in connection with the acquisition and potential additional cash consideration up to USD 550M in 2027–28. The exact post-close cash balance and pro-forma net debt cannot be inferred from the 30 September balance sheet. The nine-month FCF excludes Maverick's post-close operations.

## HPS.A quarterly FCF bridge

A six-quarter discrete-quarter panel (2025-Q1 through 2026-Q3) has now been derived from cumulative YTD interim cash-flow statements. The new panel reconciles exactly to the Q3 2025 and Q3 2026 9M filings. The key point is that 2026-Q3 CFO included a CAD 22.685M working-capital cash source; reported quarterly FCF of CAD 67.564M falls to CAD 44.879M before that source. The six-quarter table, source IDs and YTD-difference methodology are documented in `research/fcf/HPSA_QUARTERLY_FCF_2025Q1_2026Q3.md` and `data/hpsa_quarterly_fcf_ytd_2025q1_2026q3.json`.

## Historical cross-check

A first historical panel compares like-for-like periods: nine months for HPS.A and NVT, and full fiscal years for POWL.

| Company / basis | Period | Reported FCF | Pre-WC FCF | Pre-WC FCF growth vs prior same-basis period |
|---|---|---:|---:|---:|
| HPS.A 9M | 2025 | CAD (32.2)M | CAD 41.4M | — |
| HPS.A 9M | 2026 | CAD 57.6M | CAD 103.1M | +149.1% |
| NVT 9M | 2025 | USD 371.7M | USD 439.8M | — |
| NVT 9M | 2026 | USD 489.0M | USD 674.5M | +53.4% |
| POWL FY | 2024 | USD 96.8M | USD 142.1M | — |
| POWL FY | 2025 | USD 154.8M | USD 174.4M | +22.8% |
| POWL FY | 2026 | USD 415.2M | USD 230.3M | +32.1% |

POWL's pre-WC FCF CAGR from FY2024 to FY2026 is approximately 27.3%, while reported FCF CAGR is approximately 107.1%. The gap is driven by the FY2026 working-capital cash source. The 27.3% figure is still only a two-year historical CAGR, not a forecast.

HPS.A's pre-WC FCF rose 149.1% year over year, but the comparison crosses the AEG acquisition close and includes the first full quarter of AEG in 2026. NVT's pre-WC FCF rose 53.4%; the 2025 period includes five months of EPG, while the 2026 period includes nine months of EPG and excludes Maverick, which closed after quarter-end. Neither growth rate is purely organic.

## What changed in the research view

The reported FCF-yield ranking is POWL (7.15%), NVT (3.68%), HPS.A (3.52%). The pre-working-capital bridge reverses that order: HPS.A (6.31%), NVT (5.07%), POWL (3.96%). This is not an investment ranking; it shows that working-capital timing materially changes the apparent cash-generation profile.

- HPS.A's higher pre-WC yield comes with leverage and a material liability-classified award balance.
- NVT's pre-WC cash generation is strong, but the acquisition adds significant debt and a contingent earnout; pro-forma net debt must be refreshed.
- POWL's cash balance and low debt burden are attractive quality evidence, but FY2026 reported FCF benefited from contract working-capital inflows. Several years of project-cycle data are needed before treating that FCF as a steady-state run rate.

## Validation and next gate

- Reproducible current bridge and historical panel: included Python scripts.
- Unit-test coverage now includes a specific guard that PP&E plus intangible-asset capex reconciles to total capex; latest GitHub Actions validation is pending.
- Current output: 3 issuers; historical panel: 7 periods.
- Exact inputs and source URLs: data/ai_infra_fcf_snapshot_20261207.json and data/ai_infra_fcf_history_20241231_to_20260930.json.

Next: pull at least 12 quarters of CFO, contract liabilities, receivables, inventory, payables, capex and share counts. Reconcile HPS cash settlements of DSUs/PSUs/RSUs and isolate AEG's contribution. Model POWL project billing, contract assets/liabilities and cash conversion by cohort. Refresh NVT post-close debt, cash, interest and diluted shares, and isolate Maverick revenue/EBITDA/FCF. Only then build downside/base/upside FCF/share scenarios and exit P/FCF sensitivity.

No AWS, Paper ledger, broker, production, or frozen StockLens 8.0 changes were made.
