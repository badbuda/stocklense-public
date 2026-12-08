# POWL and NVT — owner cash-flow comparison (8 December 2026)

Research-only. Uses existing 7 Dec approximate market-cap observations and issuer statements. Not a price target, trade signal, or completed point-in-time factor.

| Metric | POWL FY2026 | NVT TTM Sep 2026 |
|---|---:|---:|
| Reported FCF (USD M) | 415.246 | 678.300 |
| Working capital cash contribution (USD M) | 184.898 | -140.400 |
| Pre-working-capital FCF (USD M) | 230.348 | 818.700 |
| Pre-WC FCF less SBC (alternative economic-cost proxy, USD M) | 223.558 | 781.100 |
| Reported FCF yield | 7.15% | 3.83% |
| Pre-WC FCF yield | 3.96% | 4.62% |
| Pre-WC less SBC yield | 3.85% | 4.41% |

NVT TTM is FY2025 + 9M2026 - 9M2025, excludes Maverick operations, and uses current-asset/liability operating changes consistently across periods. POWL reported FCF includes a USD 284.199M contract-assets/liabilities cash source; do not extrapolate this as recurring FCF. POWL pre-WC FCF less net cash interest received (before any tax adjustment) is USD 210.498M. Net cash interest is already inside CFO. The same applies to existing interest expense for NVT under US GAAP. Finance lease principal and maintenance capex still require verification.

## NVT acquisition financing

The USD 800M 6.15% notes were issued before quarter end. Only USD 600M term loan plus USD 250M revolver were newly drawn at close. Mechanical transaction bridge (USD M, gross principal convention):
- September gross debt 2196.6; cash 1121.8.
- Closing draw 850; purchase price 1750.
- Illustrative gross debt 3046.6; cash 221.8; net debt 2824.8.
- Maximum earnout without offset would imply net debt 3374.8.
- Gross annual financing cost at variable-rate stresses 4/6/8% is 83.2/100.2/117.2. These are gross financing costs, not exact incremental TTM costs. No acquired FCF, interest tax shield, closing adjustments, acquired cash or subsequent transactions modeled. Never present this as an actual post-close balance sheet.

## Valuation mechanics
The code calculates 54 terminal sensitivities per issuer (5/10 years, 5/10/15% total FCF growth, 0/1/2% future net share growth, exit multiples 18/22/26). For valuation ratios it uses the existing market capitalization directly, avoiding a false price derived from historical weighted-average shares. SBC-adjusted FCF is a separate diagnostic; scenarios do not subtract SBC again while also imposing future dilution.

At 22x exit and 1% annual net share growth, a 10x price in ten years requires approximately 28.9% total FCF growth annually for POWL and 27.0% for NVT. No forecast or probability assigned. These values rely on full WC normalization, which may overstate durable cash availability, especially in growth businesses.

## Source register
- POWL FY26: https://www.sec.gov/Archives/edgar/data/80420/000008042026000143/powl-20260930.htm
- NVT FY25: https://www.sec.gov/Archives/edgar/data/1720635/000162828026008608/nvt-20251231.htm
- NVT Q3 2026 release: https://www.sec.gov/Archives/edgar/data/1720635/000162828026068391/q32026nvtpressrelease.htm
- NVT Q3 2026 10-Q: https://www.sec.gov/Archives/edgar/data/1720635/000162828026068596/nvt-20260930.htm
- Notes offering: https://investors.nvent.com/press-releases/press-release-details/2026/nVent-Prices-800-0-Million-Senior-Notes-Offering/default.aspx

No historical source byte hashes or exact PIT publication timestamps verified in this pass. No production/Paper changes; full organic/acquisition FCF separation still blocked.
