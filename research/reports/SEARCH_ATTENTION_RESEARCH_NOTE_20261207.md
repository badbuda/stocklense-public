# StockLens Search — Google Trends and search-attention research
**Research date:** 7 December 2026  
**Status:** research-only; no live signal and no production integration.

## Executive finding

Search behavior is worth testing as an additional behavioral data source, especially for **market-risk early warning and investor-attention measurement**. It should not be treated as a direct directional buy signal. The literature more consistently links rising search attention to volatility and trading volume than to a stable positive or negative return direction.

A 2026 peer-reviewed study, *Google Trends–Augmented XGBoost for Market Volatility Prediction*, reports a one-month-ahead VIX>=30 prediction AUC of 0.745 and precision of 70.6%, using monthly search indices for recession, financial crisis, volatility and stock-market-crash terms over 2004-2024. The abstract reports 252 monthly observations and 68 VIX-spike episodes. This is a useful replication hypothesis, not evidence that the same performance will hold out of sample or in StockLens. [Journal article](https://www.sciencedirect.com/science/article/pii/S2214635026000213).

A 2024 systematic review of 56 studies found a relatively consistent positive relationship between Google search volume and market volatility/trading volume, while the relationship with returns varies across studies and settings. [Systematic review](https://link.springer.com/article/10.1186/s40854-023-00606-y).

## Data-source feasibility

### 1. Google Trends official API alpha

Google's official Trends API remains an alpha for selected testers. The documented design offers a rolling five-year window, daily/weekly/monthly/yearly aggregation, geographic/subregional breakdowns and consistently scaled interest that can be compared across API requests. Access is still application-based; no public self-serve key or general-availability date is documented.

- [Official API alpha page](https://developers.google.com/search/apis/trends)
- [Google's API announcement](https://developers.google.com/search/blog/2025/07/trends-api)

**Decision:** best long-term ingestion path if access is granted. Do not assume this project has alpha access.

### 2. Google Trends Explore CSV

The public UI supports manual CSV exports and longer historical windows. Its values are normalized and scaled to 0-100 for the selected request, geography and time range; they are not absolute search counts. Google uses a sample, applies privacy noise, and low-volume terms can appear as zero. One-off spikes in low-volume queries may be noise.

- [Google Trends data FAQ](https://support.google.com/trends/answer/4365533)
- [Google Trends normalization and sampling](https://newsinitiative.withgoogle.com/resources/trainings/google-trends/basics-of-google-trends/)

**Decision:** immediate bootstrap path for a small pre-registered set of terms. Use a repeated anchor term within each cohort, archive the original CSV bytes, and retain retrieval timestamp, geo, property, timeframe, query type and anchor. Treat zero / <1 as censored low-volume observations, not literal zero searches.

Google's current Advanced Compare supports up to eight comparison groups and up to 50 terms per group (Classic Explore supports five groups and 25 terms per group). The seven pre-registered cohorts therefore fit the current comparison model without splitting the registry into tiny batches. [Google Trends comparison limits](https://support.google.com/trends/answer/4359550).

### 3. Google Trends public BigQuery dataset

Google publishes the public dataset bigquery-public-data.google_trends with US top_terms and top_rising_terms tables plus international counterparts. The dataset surfaces top/rising searches, not arbitrary queries. The US tables include DMA-level rankings; international tables cover roughly 50 countries. Google documents five-year historical backfill for terms in the top/rising sets and daily refresh partitions. The BigQuery Sandbox is a practical way to explore public datasets without a paid data subscription, subject to sandbox limits.

- [Google Cloud: US Trends dataset](https://cloud.google.com/blog/products/data-analytics/top-25-google-search-terms-now-in-bigquery)
- [Google Cloud: international Trends dataset](https://cloud.google.com/blog/products/data-analytics/international-google-trends-datasets-in-bigquery)
- [Google Trends BigQuery help](https://support.google.com/trends/answer/12764470)
- [BigQuery public dataset access](https://docs.cloud.google.com/bigquery/public-data)

**Decision:** best immediate source for discovering emerging terms and geographic breadth. Use the supplied SQL with a constant refresh_date partition filter. It cannot replace a full arbitrary-term time series.

### 4. Cross-engine validation — Microsoft Ads, Google Ads and Similarweb

Google Trends remains the primary behavioral-attention source, but a second search provider can help determine whether a spike is broad-based or specific to Google's audience.

- **Microsoft Advertising Keyword Planner / Ad Insight API:** returns keyword ideas and historical monthly search counts by location/network. The UI's headline statistic is usually a 12-month average; the API can return monthly search counts. This is useful as a lower-frequency cross-check, not as a daily signal. [Microsoft API guide](https://learn.microsoft.com/en-us/advertising/guides/keyword-ideas-traffic-estimates?view=bingads-13) and [Keyword Planner statistics](https://help.ads.microsoft.com/apex/index/3/en-gb/56696).
- **Google Ads API historical metrics:** provides average monthly searches and monthly search volumes for up to four years, subject to Google Ads account/developer-token access and the API's planning semantics. This is a second Google data product, not independent search-engine confirmation. [Google Ads API](https://developers.google.com/google-ads/api/docs/keyword-planning/generate-historical-metrics).
- **Bing Webmaster Tools:** reports query impressions and clicks for sites the account owns, with up to six months of history. It is not a global search-volume feed and should only be used if StockLens or a related owned site has relevant organic search traffic. [Bing Search Performance](https://www.bing.com/webmasters/help/search-performance-c680da36).
- **Similarweb Search Intelligence API:** offers keyword search-volume, click and intent metrics, including latest-month/28-day views. It is a paid provider; defer it until the free Google Trends/BigQuery layer demonstrates incremental value. [Similarweb API data](https://docs.similarweb.com/api-v5/guides/available-data).

**Decision:** keep Google Trends + BigQuery as the first experiment. Add Microsoft monthly search counts only as a cross-provider robustness check; do not pay for Similarweb until the first model clears out-of-sample tests.

### 5. What not to build on

The well-known pytrends library is archived and the unofficial UI endpoints are rate-limited/undocumented. Do not make an institutional research pipeline depend on reverse-engineered endpoints. Google Trends' own FAQ also warns that autocomplete is algorithmically filtered and is not a reliable substitute for search-volume measurement.

## Pre-registered hypotheses

| Hypothesis | Target | Features | Required benchmark |
|---|---|---|---|
| H1: crisis attention leads risk spikes | VIX>=30 and realized-volatility spike 1-4 weeks/months ahead | Crisis-query z-scores, momentum, acceleration, breadth | VIX/VIX3M, realized volatility, credit spreads, trend |
| H2: broad search attention adds information beyond one viral term | Next 4/8/12-week QQQ drawdown and volatility | Fraction of crisis terms rising, cross-term dispersion, geography breadth | Price-only baseline and matched placebo terms |
| H3: sector search interest helps identify emerging bottlenecks | Sector ETF and constituent relative returns 4/12/26 weeks ahead | AI infrastructure, HBM, optical, power, transformers, cooling query momentum | Sector momentum, news volume and simple buy-and-hold |
| H4: search attention is a risk/attention feature, not a directional signal | Abnormal volume, realized volatility, drawdown | Company/topic query attention and acceleration | Market cap, momentum and news attention controls |
| H5: safe-haven attention can help identify risk-off regimes | Gold vs QQQ, TLT and cash relative performance | Gold/Treasury/USD attention and crisis breadth | VIX, real yields, USD, credit spreads |

## Feature design

The initial implementation in research/search_attention/features.py computes:

- **Prior-only rolling z-score:** current interest versus the previous 52 observations, requiring at least 26 prior observations. The current week is excluded from its own baseline.
- **4-week momentum:** change in the 0-100 interest index versus four observations earlier.
- **4-week acceleration:** change in 4-week momentum versus the preceding four-week block.
- **Crisis breadth:** share of valid crisis terms whose prior-only z-score exceeds a predeclared threshold.
- **Coverage:** share of terms with sufficient history; low-volume/censored terms remain missing.
- **Availability timestamp:** each observation retains when it was actually retrieved. The parser computes SHA-256 over the raw CSV bytes and stores it with every observation. Historical backfills downloaded today are not retroactively available in past periods.

The UI CSV parser requires a shared anchor term. It preserves raw values and flags zero / <1 as censored. No absolute search volume is inferred.

## Initial query registry

The first registry contains seven cohorts: crisis core, macro stress, safe haven, AI infrastructure, grid and energy, and two company-discovery cohorts. The exact terms and anchors are in the [search-attention term registry](../data/search_attention_term_registry_20261207.json).

Company names should use Google Trends Topics where available, while exact search terms and tickers should be separate variants. Web Search and News Search must be collected separately.


### CSV ingestion command

A weekly Google Trends UI export can be ingested without network credentials:

1. Export the CSV from Google Trends Explore.
2. Copy and edit the [metadata template](../data/google_trends_metadata_template_20261207.json), especially retrieval timestamp, geography, anchor and batch ID.
3. Run: `python -m research.search_attention.ingest_csv --csv /path/to/google_trends_export.csv --metadata /path/to/google_trends_metadata.json --archive-root /path/to/search_attention/raw --parsed-output /path/to/search_attention/observations.json`.

The command stores the exact raw bytes in a content-addressed archive, writes a metadata sidecar and emits parsed observations with the same SHA-256.

## Backtest protocol — mandatory before StockLens integration

1. **Data capture:** archive raw CSV/API response, retrieval timestamp, source, geography, property, query type, anchor, timeframe and SHA-256. Historical backfills are exploratory; only snapshots captured near the period are point-in-time eligible.
2. **Frequency and lag:** weekly features after the weekly period closes; use lag-1 and next-session execution. Never use a search observation before its actual retrieval time.
3. **Targets:** VIX>=30, realized-volatility top decile, QQQ drawdown >=10%, and relative sector returns over 4/8/12/26 weeks.
4. **Baselines:** frozen StockLens 8.0 / price-only risk model, VIX/VIX3M, realized volatility, credit spreads and breadth. Test search-only and search-plus-baseline separately.
5. **Validation:** expanding walk-forward, purged time splits, crisis leave-one-out, multiple horizons, and a clean holdout. Report AUC, PR-AUC, Brier score, calibration, precision/recall, false alarms, lead time and economic utility.
6. **Placebos:** weather, sports, celebrity and matched random terms; shuffled dates; non-financial high-volume anchors. If the search layer cannot beat these, discard it.
7. **Robustness:** US versus global, Web versus News, exact term versus Topic, low-volume censoring, query revisions, anchor choice and retrieval latency.
8. **Promotion gate:** no production feature until incremental value is demonstrated after costs, lag-1 execution, multiple-testing correction and out-of-sample validation.

## Current implementation status

- Research note and query registry added.
- CSV ingestion parser and prior-only feature builder added.
- Availability-time guard prevents a historical backfill from being treated as if it was known in the past.
- Seven unit tests cover anchor enforcement, censored values, raw-byte archival/hash integrity, weekly-frequency enforcement, no-lookahead features, as-of availability and breadth/coverage.
- BigQuery SQL starter queries added for US top-rising and top terms.
- No live Google Trends data has been ingested yet, because official API access is restricted and this environment has no authenticated BigQuery project. The pipeline is ready for CSV exports and for future API/BigQuery credentials.
- No StockLens 8.0 changes, AWS deployment, Paper ledger changes or live trading.

## Decision

Proceed with a **research-only Search Attention sleeve**. The strongest first use case is market-risk early warning, followed by sector/theme discovery. Do not use raw search spikes to buy stocks. Search data must earn its place by improving a price/macro baseline in genuinely out-of-sample tests.
