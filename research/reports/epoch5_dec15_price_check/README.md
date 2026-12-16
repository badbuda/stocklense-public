# Daily price cross-check for 15 modeled ST sessions

Compare the published daily open and close of QQQ and TQQQ over November 24–December 15, 2026. Use the two date and target columns from the [read-only ledger export](https://github.com/badbuda/stocklense-public/actions/runs/49768058730/artifacts/16982818371). Run from the repository root:

    dir=research/reports/epoch5_dec15_price_check
    python -m research.epoch5_daily_price_comparison "$dir" "$dir/sessions.csv"

The six pinned responses were fetched on December 16. The dates use UTC epoch seconds for Yahoo requests. Replace SYMBOL with QQQ or TQQQ.

* Nasdaq: https://api.nasdaq.com/api/quote/SYMBOL/historical?assetclass=etf&fromdate=2026-11-24&todate=2026-12-15&limit=30
* Yahoo interval: https://query1.finance.yahoo.com/v8/finance/chart/SYMBOL?period1=1795478400&period2=1797379200&interval=1d
* Yahoo final day: https://query1.finance.yahoo.com/v8/finance/chart/SYMBOL?period1=1797292800&period2=1797379200&interval=1d

Compare the Nasdaq published historical fields to Yahoo quote fields (open/close). The Yahoo interval omitted both final closing fields. The separately fetched final-day observations supply those two values. The JSON report identifies each substitution and hashes every raw response. The one-cent tolerance is a diagnostic choice for this comparison. The December 15 QQQ open differed by approximately USD 0.11. The strategy entered at the start of the window and kept its target throughout, so a December 15 opening price difference had no direct effect on trading in this daily replay.

Daily price agreement across two published sources cannot establish upstream feed independence, minute execution prices, or treatment of corporate actions outside this sample. The disputed December 7 09:32 ET TQQQ price still needs original ingest evidence and another minute feed.
