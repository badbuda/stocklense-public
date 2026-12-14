# FIFO tax and turnover under four rebalance bands

Use the [published history snapshot](https://github.com/badbuda/stocklense-public/blob/14c223a82e60a16ea2bd3762341b096136b1cf81/docs/portal-history.json). From the repository root run

    git show 14c223a82e60a16ea2bd3762341b096136b1cf81:docs/portal-history.json > /tmp/sl51-history.json
    python -m research.historical_band_tax /tmp/sl51-history.json

The 4,235 sessions cover February 11, 2010 through December 11, 2026. Each full or calendar-year run starts with USD 100,000 and empty lots. Prior-session leverage and whole shares come from the existing research model. Both modeled intraday legs use adjusted daily opens. The 0, 25, 50 and 100 bp bands apply only to unchanged signals. Changed targets always rebalance. Fees are 2 bp and modeled slippage is 10 bp per side.

The [Bank of Israel historical USD series](https://edge.boi.gov.il/FusionEdgeServer/sdmx/v2/data/dataflow/BOI.STATISTICS/EXR/1.0/RER_USD_ILS.D?startperiod=2010-02-01&endperiod=2026-12-11&format=csv) is stored as date and value in fx.csv. To avoid intraday lookahead the experiment uses the last strictly prior dated rate (maximum age seven days). This is a retrospective FX series. The two cash-flow scenarios apply the project's illustrative FIFO model, charging assessed taxes at sale or at terminal liquidation. Results use adjusted ETF unit prices, exclude account-specific taxes and settlement, and include a terminal sale with fees and slippage. Drawdowns use closing NAV before terminal liquidation. Annual slices include a partial 2026 and are retrospective.

Under immediate withholding, widening 50 to 100 bp lowers aggregate traded notional by USD 2.62 million, and lowers modeled terminal after-tax value by USD 39,160. Results change direction across year slices. Actual minute auction data, broker tax lots and independent holdout remain outstanding.

## December 14 per-order minimum size experiment

Reproduce notional.csv with `python -m research.historical_notional_tax /tmp/sl51-history.json`. Each run keeps the 50 bp drift band. Minimum executable order sizes of USD 0, 100, 500 and 1,000 apply to each unchanged-signal leg after whole-share and affordability checks. Initial allocation, signal transitions and cash exits bypass the floor. The fixed USD threshold becomes proportionally smaller as the account grows.

Across all 4,235 sessions under immediate modeled withholding, the USD 1,000 floor reduced the order count from 536 to 470 while increasing traded notional from USD 137.20m to USD 137.61m. Terminal modeled after-tax wealth increased from USD 6,690,197 to USD 6,712,433. Closing NAV maximum drawdown was 57.18% in both cases to two decimals. These retrospective comparisons share the input, tax and execution limitations above.
