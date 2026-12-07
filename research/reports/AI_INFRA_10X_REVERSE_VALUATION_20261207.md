# StockLens — AI infrastructure 10x reverse-valuation hurdles
**Snapshot:** 7 December 2026  
**Status:** research-only scenario calculator; not a price target, forecast, fair-value estimate or investment recommendation.

## Purpose

The AI infrastructure bottleneck map already separates physical scarcity from supplier economics across 12 companies. This batch adds a transparent reverse-valuation hurdle for six power / cooling / grid-to-rack suppliers with dated price-to-sales snapshots.

The question is: what revenue growth would have to occur for the current shareholder to earn 10x per share, under different exit sales multiples and dilution assumptions? This is not a prediction of which company will 10x.

## Method

For a 10x per-share equity outcome after n years:

- Required market cap = current market cap × 10 × (1 + annual dilution)^n
- Required revenue factor = 10 × current P/S × (1 + annual dilution)^n ÷ exit P/S
- Required revenue CAGR = required revenue factor^(1/n) − 1

The model enumerates 6 companies × 2 horizons (5 and 10 years) × 4 exit P/S multiples (2x, 3x, 5x, 8x) × 4 annual dilution assumptions (0%, 1%, 3%, 5%) = **192 scenarios**.

This is a market-cap/revenue hurdle, not a full DCF. It excludes dividends, taxes, FX, net-debt changes, margins, capex, working capital, buybacks, acquisitions, and changes in business mix. Revenue CAGR is not EPS or FCF CAGR. P/S is only a simplifying bridge; an industrial supplier can grow revenue while destroying value if margins and cash conversion deteriorate.

## Dated valuation inputs

| Company | Market cap | P/S | Forward P/E | Valuation snapshot |
|---|---:|---:|---:|---|
| HPS.A | CAD 2.18B | 1.77x | 16.36x | 7 Dec, 10:36 ET |
| POWL | USD 5.81B | 4.90x | 20.23x | 7 Dec, 09:37 ET |
| NVT | USD 17.73B | 3.35x* | 16.80x | 7 Dec, 11:10 ET |
| VRT | USD 67.80B | 5.23x | 18.94x | 7 Dec, 11:22 ET |
| GEV | USD 189.90B | 4.69x | 31.13x | 7 Dec, 12:33 ET |
| ETN | USD 133.17B | 4.16x | 21.39x | 4 Dec close |

* NVT P/S is calculated from same-day market cap (USD 17.73B) divided by TTM revenue (USD 5.29B). ETN is explicitly one trading session older. These are approximate third-party market snapshots, not audited figures. Market caps remain in local currencies; do not compare CAD and USD absolute values directly.

## Central sensitivity: 10x per-share in 10 years, 3% annual share dilution

| Company | Required equity value | Revenue CAGR at 3x exit P/S | At 5x | At 8x |
|---|---:|---:|---:|---:|
| HPS.A | CAD 29.3B | 23.0% | 16.9% | 11.5% |
| POWL | USD 78.1B | 36.2% | 29.4% | 23.5% |
| NVT | USD 238.3B | 31.1% | 24.6% | 18.9% |
| VRT | USD 911.2B | 37.1% | 30.3% | 24.3% |
| GEV | USD 2.55T | 35.6% | 28.8% | 22.9% |
| ETN | USD 1.79T | 34.0% | 27.3% | 21.5% |

The 3% dilution assumption increases the required equity-market-cap endpoint from 10x to 13.44x over ten years. It is a stress assumption, not a forecast.

### Five-year hurdle

At 3% annual dilution and a 5x exit P/S, required revenue CAGR is approximately HPS.A 32.6%, POWL 62.6%, NVT 50.7%, VRT 64.7%, GEV 61.2%, and ETN 57.3%. A 10x-in-five-years claim is therefore especially demanding for established infrastructure suppliers unless revenue, margins and the valuation multiple all expand materially.

## Interpretation

- **HPS.A:** lowest arithmetic hurdle in this group because its starting P/S is 1.77x. At a 5x exit P/S, the ten-year hurdle is 16.9% revenue growth with 3% dilution. But acquisition-related net debt, AEG's contribution to reported growth, a short weighted backlog tenor, and a prior rerating matter. A high exit multiple is not guaranteed.
- **POWL:** strong FY2026 orders/backlog and cash generation, but at a 4.90x starting P/S the hurdle is 29.4% annual revenue growth at a 5x exit multiple. Data-centre share of total backlog is not fully disclosed.
- **NVT:** 24.6% annual revenue growth is required at a 5x exit multiple. Organic growth and FCF are strong, but Maverick integration, leverage, acquired-versus-organic growth and future dilution need monitoring.
- **VRT:** direct exposure and exceptional Q3 order acceleration, but the modeled terminal equity value exceeds USD 900B. Working capital, capacity, execution and competition matter.
- **GEV / ETN:** robust electrification businesses, but even an 8x exit P/S leaves a 22.9% and 21.5% ten-year revenue CAGR hurdle respectively, with terminal equity values around USD 2.55T and USD 1.79T.

## Research queue (not an investment ranking)

1. HPS.A — reverse-valuation optionality; prove organic growth, debt reduction, cash conversion and backlog conversion.
2. NVT — growth plus acquisition execution; measure acquired-versus-organic data-centre revenue, leverage and FCF after integration.
3. POWL — quality and backlog conversion; the starting sales multiple creates a high growth hurdle.
4. VRT — direct exposure, but very large terminal size requirement.
5. GEV / ETN — large incumbents; 10x is a low-base-rate outcome from current equity values.

This ordering is a research queue based on arithmetic hurdles and evidence gaps, not a forecast or buy/sell list.

## Validation and next gate

The scenario grid contains 192 rows and the included unit tests pass 5/5. The data input stores source URLs and snapshot timestamps. Next, build a per-share FCF model for HPS.A, POWL and NVT: organic versus acquired revenue, margins, tax, capex, working capital, net debt, interest expense, diluted shares and SBC. Use downside/base/upside cases and test returns at lower exit FCF multiples.

No AWS, Paper ledger, broker, production, or frozen StockLens 8.0 changes were made.
